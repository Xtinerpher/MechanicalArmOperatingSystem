#!/usr/bin/env bash
# Validate the installed RobotArm math service in this workspace only.
set -eo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
mkdir -p artifacts/task17
run_dir="$(mktemp -d "$root/artifacts/task17/math-XXXXXX")"
exec > >(tee "$run_dir/validation.log") 2>&1
source ros2_dofbot_ws/setenv.sh
export ROS_DOMAIN_ID=84 ROS_LOCALHOST_ONLY=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export DOFBOT_RUN_ROS_IK_TESTS=1
timeout 240s python - "$root" "$run_dir" <<'PY'
import json
from pathlib import Path
import subprocess
import sys
import unittest

import rclpy
from dofbot_info.srv import Kinemarics
from rclpy.node import Node

root, run_dir = map(Path, sys.argv[1:])


def service_available(timeout):
    rclpy.init()
    node = Node("task17_ci_readiness")
    try:
        client = node.create_client(Kinemarics, "trial_service")
        return client.wait_for_service(timeout_sec=timeout)
    finally:
        node.destroy_node()
        rclpy.shutdown()


def count_service_tests(suite):
    count = 0
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            count += count_service_tests(test)
        elif test.id().startswith("test_kinematics.KinematicsServiceTests."):
            count += 1
    return count


if service_available(1.0):
    raise SystemExit("ROS domain 84 already has trial_service; stop that validation before retrying")

server_path = root / "ros2_dofbot_ws/install/dofbot_moveit/lib/dofbot_moveit/dofbot_server"
with (run_dir / "server.log").open("w") as server_log:
    server = subprocess.Popen([str(server_path)], stdout=server_log, stderr=subprocess.STDOUT)
    try:
        if not service_available(30.0):
            raise SystemExit("IK service did not become ready; inspect server.log")
        suite = unittest.defaultTestLoader.discover(
            str(root / "ros2_dofbot_ws/src/dofbot_garbage_yolov5/test")
        )
        service_tests = count_service_tests(suite)
        if not service_tests:
            raise SystemExit("No real IK/FK service tests discovered; device validation cannot pass")
        print(f"Required real IK/FK service tests discovered: {service_tests}")
        result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
        passed = result.testsRun > 0 and result.wasSuccessful() and not result.skipped
        (run_dir / "result.json").write_text(json.dumps({
            "tests_run": result.testsRun,
            "service_tests_discovered": service_tests,
            "failures": len(result.failures),
            "errors": len(result.errors),
            "skipped": len(result.skipped),
            "success": bool(passed),
        }, indent=2) + "\n")
        if not passed:
            raise SystemExit("Device tests must pass with no skipped cases")
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
PY

printf 'IK/FK validation passed. Evidence: %s\n' "$run_dir"
