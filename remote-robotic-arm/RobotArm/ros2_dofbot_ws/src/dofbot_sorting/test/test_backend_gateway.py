"""Bounded ROS waits tested without ROS, plus a generated-type Humble smoke test."""

from concurrent.futures import Future, ThreadPoolExecutor
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from threading import Event, Thread
import time
from types import SimpleNamespace
import unittest
from uuid import uuid4

from test_backend_storage import BackendFixture, PACKAGE
from dofbot_sorting.backend_cli import writer_lock
from dofbot_sorting.backend_contracts import BackendError, Control
from dofbot_sorting.ros_web import RosGateway


class FakeClient:
    def __init__(self):
        self.future = Future()
        self.called = Event()
        self.call_count = self.removed = 0

    def wait_for_service(self, timeout_sec):
        return True

    def call_async(self, request):
        self.call_count += 1
        self.called.set()
        return self.future

    def remove_pending_request(self, future):
        self.removed += 1


class GatewayTests(unittest.TestCase):
    def fake(self):
        gateway = RosGateway(timeout_seconds=0.05, max_pending=1)
        gateway.started = True
        client = FakeClient()
        gateway.clients = {"control": client}
        gateway.types = {"control": SimpleNamespace(Request=SimpleNamespace)}
        self.addCleanup(gateway.close)
        return gateway, client

    def test_timeout_releases_capacity_without_retry_or_remote_cancellation(self):
        gateway, client = self.fake()
        request = Control("timeout", "page", "start", ("red",))
        started = time.monotonic()
        with self.assertRaises(BackendError) as error:
            gateway.control(request)
        self.assertEqual(error.exception.status, 504)
        self.assertEqual(error.exception.request_id, "timeout")
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertEqual(client.call_count, 1)
        self.assertEqual(client.removed, 1)
        self.assertFalse(client.future.cancelled())
        self.assertFalse(gateway.pending)
        self.assertTrue(gateway.capacity.acquire(blocking=False))
        gateway.capacity.release()
        client.future.set_result(SimpleNamespace(request_id="timeout", accepted=True, batch_id="late", state="running", reason=""))
        self.assertEqual(client.call_count, 1)

    def test_shutdown_unblocks_pending_and_overload_is_bounded(self):
        gateway, client = self.fake()
        gateway.timeout = 2
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(gateway.control, Control("pending", "page", "start", ("red",)))
            self.assertTrue(client.called.wait(1))
            with self.assertRaises(BackendError) as error:
                gateway.control(Control("overload", "page", "start", ("blue",)))
            self.assertEqual(error.exception.status, 503)
            gateway.close()
            with self.assertRaises(BackendError) as error:
                pending.result(timeout=1)
            self.assertEqual(error.exception.status, 503)
        gateway.close()
        self.assertEqual(client.removed, 1)
        self.assertFalse(gateway.pending)

    def test_mismatched_or_empty_correlation_never_becomes_final_rejection(self):
        gateway, client = self.fake()
        client.future.set_result(SimpleNamespace(request_id="", accepted=False))
        with self.assertRaises(BackendError) as error:
            gateway.control(Control("wanted", "page", "start", ("red",)))
        self.assertEqual(error.exception.status, 503)

    def test_ros_protocol_error_preserves_conflict_status_and_request_id(self):
        gateway, client = self.fake()
        client.future.set_result(SimpleNamespace(request_id="conflict", error_code="request_conflict", reason="different parameters"))
        with self.assertRaises(BackendError) as error:
            gateway.control(Control("conflict", "page", "start", ("red",)))
        self.assertEqual(error.exception.status, 409)
        self.assertEqual(error.exception.request_id, "conflict")


class WriterLockTests(BackendFixture):
    def test_second_process_cannot_start_writer_until_first_releases_lock(self):
        code = "from dofbot_sorting.backend_cli import writer_lock\nwith writer_lock(" + repr(str(self.path)) + "):\n    pass\n"
        env = {**os.environ, "PYTHONPATH": str(PACKAGE)}
        with writer_lock(self.path):
            blocked = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, timeout=5)
            self.assertNotEqual(blocked.returncode, 0)
        available = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, timeout=5)
        self.assertEqual(available.returncode, 0, available.stderr.decode())


@unittest.skipIf(importlib.util.find_spec("rclpy") is None, "requires rebuilt dofbot_info and ROS 2 Humble")
class RosBackendIntegrationTests(BackendFixture):
    def test_real_generated_services_control_dedup_and_resolution_without_devices(self):
        import rclpy
        from rclpy.context import Context
        from rclpy.executors import SingleThreadedExecutor
        from dofbot_sorting.ros_backend import create_control_node

        self.service.session("release", "page")
        # Real DDS timing uses a real monotonic lease for this integration test.
        from dofbot_sorting.control import CoordinatorControl
        self.service = CoordinatorControl(self.store, probe=self.probe)
        context = Context()
        rclpy.init(context=context)
        namespace = "test_backend_" + uuid4().hex
        node = create_control_node(self.service, context=context, namespace=namespace)
        executor = SingleThreadedExecutor(context=context)
        executor.add_node(node)
        thread = Thread(target=executor.spin, daemon=True)
        thread.start()
        gateway = RosGateway(namespace=namespace, timeout_seconds=3)
        try:
            gateway.start()
            self.assertEqual(gateway.session("query", "browser")["role"], "reader")
            self.assertEqual(gateway.session("claim", "browser")["role"], "controller")
            request = Control("ros-start", "browser", "start", ("red",))
            first = gateway.control(request)
            self.assertTrue(first["accepted"])
            self.assertEqual(gateway.control(request), first)
            with self.assertRaises(BackendError) as error:
                gateway.control(Control("ros-start", "browser", "start", ("blue",)))
            self.assertEqual(error.exception.status, 409)
            self.assertEqual(gateway.request_status("ros-start", "browser")["resolution"], "accepted")
            self.assertTrue(gateway.heartbeat(first["batch_id"], "browser")["accepted"])
            self.assertFalse(gateway.readiness()["ready"])
            cancelled = Control("cancelled", "browser", "start", ("blue",))
            self.assertFalse(gateway.control(cancelled, resolve=True)["accepted"])
            self.assertFalse(gateway.control(cancelled)["accepted"])
            self.assertEqual(self.queries.history()["total"], 1)
        finally:
            gateway.close()
            executor.shutdown(timeout_sec=3)
            thread.join(timeout=3)
            executor.remove_node(node)
            node.destroy_node()
            context.shutdown()
        self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
