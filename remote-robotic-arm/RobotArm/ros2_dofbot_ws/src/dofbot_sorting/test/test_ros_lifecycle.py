"""Check interruption at the installed no-motion process boundary."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import textwrap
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
    def test_interrupt_during_child_creation_reaps_the_child(self):
        # Hold the real child handle at the subprocess boundary until a signal
        # arrives, so both stop signals exercise the startup ownership gap.
        bootstrap = textwrap.dedent('''
            from pathlib import Path
            import runpy
            import signal
            import subprocess
            import sys
            import time

            root = Path(sys.argv[1])
            create_process = subprocess.Popen

            def pending_spawn(*args, **kwargs):
                child = create_process(*args, **kwargs)
                handlers = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}

                def received(signum, frame):
                    (root / "signal").touch()
                    handlers[signum](signum, frame)

                for signum in handlers:
                    signal.signal(signum, received)
                (root / "pending").write_text(str(child.pid))
                (root / "pending").rename(root / "ready")
                while not (root / "release").exists():
                    time.sleep(0.01)
                return child

            subprocess.Popen = pending_spawn
            runpy.run_module("dofbot_sorting.ros_smoke", run_name="__main__")
        ''')
        for interrupt in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(interrupt=interrupt.name), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                proc = subprocess.Popen(
                    [sys.executable, "-c", bootstrap, folder],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                child_pid = None
                try:
                    for event in ("ready", "signal"):
                        deadline = time.monotonic() + 5.0
                        while (not (root / event).exists() and proc.poll() is None
                               and time.monotonic() < deadline):
                            time.sleep(0.01)
                        self.assertTrue((root / event).exists(), f"smoke did not report {event}")
                        if event == "ready":
                            child_pid = int((root / event).read_text())
                            os.killpg(proc.pid, interrupt)
                    (root / "release").touch()
                    proc.wait(timeout=10)
                    self.assertEqual(proc.returncode, 0)
                    self.assertFalse(Path(f"/proc/{child_pid}").exists())
                finally:
                    (root / "release").touch()
                    if proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=10)
                    if child_pid is not None and Path(f"/proc/{child_pid}").exists():
                        try:
                            os.killpg(child_pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass

    def test_interrupting_smoke_also_stops_its_substitute_child(self):
        for interrupt in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(interrupt=interrupt.name):
                proc = subprocess.Popen(
                    [sys.executable, "-m", "dofbot_sorting.ros_smoke"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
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
                    proc.wait(timeout=10)
                    self.assertEqual(proc.returncode, 0)
                    self.assertFalse(Path(f"/proc/{child_pid}").exists())
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGKILL)
                    if child_pid is not None and Path(f"/proc/{child_pid}").exists():
                        os.killpg(child_pid, signal.SIGKILL)
