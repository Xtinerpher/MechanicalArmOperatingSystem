"""Check interruption at the installed no-motion process boundary."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import unittest

try:
    import rclpy
except ModuleNotFoundError as error:
    if error.name != "rclpy":
        raise
    rclpy = None


@unittest.skipIf(rclpy is None, "Humble lifecycle tests run in Docker")
class RosLifecycleTests(unittest.TestCase):
    def test_interrupting_smoke_also_stops_its_substitute_child(self):
        for interrupt in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(interrupt=interrupt.name):
                proc = subprocess.Popen(
                    [sys.executable, "-m", "dofbot_sorting.ros_smoke"],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                    start_new_session=True,
                )
                child_pid = None
                try:
                    children = Path(f"/proc/{proc.pid}/task/{proc.pid}/children")
                    deadline = time.monotonic() + 5.0
                    while proc.poll() is None and time.monotonic() < deadline:
                        pids = children.read_text().split()
                        if pids:
                            child_pid = int(pids[0])
                            break
                        time.sleep(0.01)
                    self.assertIsNotNone(child_pid, "smoke did not start its substitute child")
                    os.killpg(proc.pid, interrupt)
                    output, _ = proc.communicate(timeout=10)
                    self.assertEqual(proc.returncode, 0, output)
                    self.assertNotIn("rcl_shutdown already called", output)
                    self.assertFalse(Path(f"/proc/{child_pid}").exists(), output)
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGKILL)
                    if child_pid is not None and Path(f"/proc/{child_pid}").exists():
                        os.killpg(child_pid, signal.SIGKILL)
                    proc.communicate(timeout=5)
