"""Start an installed ROS substitute, observe once, and verify process cleanup."""

import json
import os
import signal
import subprocess
import sys
from uuid import uuid4

import rclpy
from dofbot_info.action import Motion
from dofbot_info.srv import BatchStatus, Scan

from .ros_client import SortingClient


def main():
    namespace = "sorting_smoke_" + uuid4().hex
    rclpy.init()
    client = SortingClient(namespace=namespace)
    proc = None
    try:
        proc = subprocess.Popen([
            sys.executable, "-m", "dofbot_sorting.ros_substitute",
            "--ros-args", "-r", "__ns:=/" + namespace,
        ], start_new_session=True)
        status = client.motion(Motion.Goal(command_id="smoke-observe", action="observe"))
        if status.state != "completed" or status.command_id != "smoke-observe":
            raise RuntimeError(f"unexpected motion result: {status}")
        scan = client.scan(Scan.Request(batch_id="smoke", scan_id="smoke-scan"))
        if scan.status != "OK" or scan.scan_id != "smoke-scan":
            raise RuntimeError("scan contract smoke failed")
        if client.status(BatchStatus.Request()).found:
            raise RuntimeError("no-motion smoke unexpectedly created a batch")
        print(json.dumps({"command_id": status.command_id, "state": status.state,
                          "scan_id": scan.scan_id, "devices": "substitutes"}))
    finally:
        try:
            if proc is not None:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGINT)
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait()
                        raise RuntimeError("substitute failed to shut down within five seconds")
                if proc.returncode:
                    raise RuntimeError(f"substitute exited with code {proc.returncode}")
        finally:
            try:
                client.close()
            finally:
                rclpy.try_shutdown()
    print("PASS: installed ROS Service/Action no-motion startup and clean shutdown")


if __name__ == "__main__":
    main()
