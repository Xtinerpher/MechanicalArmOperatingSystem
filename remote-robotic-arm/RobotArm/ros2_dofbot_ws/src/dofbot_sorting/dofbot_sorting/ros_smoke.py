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
from rclpy.signals import SignalHandlerOptions

from .ros_client import SortingClient


def main():
    namespace = "sorting_smoke_" + uuid4().hex
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    client = SortingClient(namespace=namespace)
    proc = None
    interrupted = False
    spawning_child = False

    def interrupt(signum, frame):
        nonlocal interrupted
        if spawning_child:
            interrupted = True
            return
        raise KeyboardInterrupt

    previous_handlers = {
        signum: signal.signal(signum, interrupt)
        for signum in (signal.SIGINT, signal.SIGTERM)
    }
    try:
        # A child can exist before Popen returns its handle. Defer the stop
        # exception until assignment so finally can always terminate and reap it.
        spawning_child = True
        try:
            proc = subprocess.Popen([
                sys.executable, "-m", "dofbot_sorting.ros_substitute",
                "--ros-args", "-r", "__ns:=/" + namespace,
            ], start_new_session=True)
        finally:
            spawning_child = False
        if interrupted:
            raise KeyboardInterrupt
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
    except KeyboardInterrupt:
        # Treat an external stop as handled after the child is reaped below.
        interrupted = True
    except Exception:
        # A signal can invalidate the context before rclpy raises KeyboardInterrupt.
        # Preserve ordinary failures while allowing that interrupted cleanup path.
        if rclpy.ok():
            raise
        interrupted = True
    finally:
        for signum in previous_handlers:
            signal.signal(signum, signal.SIG_IGN)
        try:
            try:
                if proc is not None:
                    if proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGINT)
                        try:
                            proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            os.killpg(proc.pid, signal.SIGKILL)
                            proc.wait()
                            raise RuntimeError(
                                "substitute failed to shut down within five seconds"
                            )
                    if proc.returncode and not interrupted:
                        raise RuntimeError(f"substitute exited with code {proc.returncode}")
            finally:
                try:
                    client.close()
                except Exception:
                    if rclpy.ok():
                        raise
                finally:
                    rclpy.try_shutdown()
        finally:
            for signum, handler in previous_handlers.items():
                signal.signal(signum, handler)
    if not interrupted:
        print("PASS: installed ROS Service/Action no-motion startup and clean shutdown")


if __name__ == "__main__":
    main()
