"""Concurrent bounded ROS service gateway; executor is owned by one background thread.

Separate from SortingClient, whose spin-until-complete API is deliberately sequential.
Only control/session/readiness/heartbeat clients exist here: no Motion or Scan client.
"""

from threading import BoundedSemaphore, Event, Lock, Thread
import time
from datetime import datetime, timezone
import json

from .backend_contracts import BackendError, DEVICES, timestamp


class RosGateway:
    def __init__(self, *, timeout_seconds=3.0, namespace="sorting", max_pending=16):
        if timeout_seconds <= 0 or max_pending < 1:
            raise ValueError("invalid gateway limits")
        self.timeout = timeout_seconds
        self.namespace = namespace
        self.capacity = BoundedSemaphore(max_pending)
        self.lock = Lock()
        self.pending = set()
        self.device_sample = self.device_event = None
        self.preview = None
        self.motion_display = None
        self.started, self.closed = False, False
        self.context = self.node = self.executor = self.thread = None

    def start(self):
        if self.closed:
            raise RuntimeError("closed ROS gateway cannot be restarted")
        if self.started:
            return
        import rclpy
        from rclpy.context import Context
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.node import Node
        from dofbot_info.srv import BatchControl, ControlRequestStatus, ControlRequestResolve, ControlSession, RuntimeReadiness, SessionHeartbeat

        self.context = Context()
        try:
            rclpy.init(context=self.context)
            self.node = Node("sorting_web_client", context=self.context, namespace=self.namespace)
            definitions = {"device": (BatchControl, "device_control"), "control": (BatchControl, "batch_control"), "resolve": (ControlRequestResolve, "control_request_resolve"),
                           "request_status": (ControlRequestStatus, "control_request_status"), "session": (ControlSession, "control_session"),
                           "readiness": (RuntimeReadiness, "runtime_readiness"), "heartbeat": (SessionHeartbeat, "session_heartbeat")}
            self.types = {key: value[0] for key, value in definitions.items()}
            self.clients = {key: self.node.create_client(kind, endpoint) for key, (kind, endpoint) in definitions.items()}
            from rclpy.qos import qos_profile_sensor_data, QoSProfile
            from sensor_msgs.msg import CompressedImage
            from std_msgs.msg import String

            self.node.create_subscription(
                CompressedImage, "camera_preview", self._preview_received,
                QoSProfile(depth=1, reliability=qos_profile_sensor_data.reliability))
            self.node.create_subscription(String, "device_samples", self._device_received, 30)
            self.node.create_subscription(String, "motion_display", self._motion_received, 10)
            self.executor = SingleThreadedExecutor(context=self.context)
            self.executor.add_node(self.node)
            self.thread = Thread(target=self.executor.spin, name="web-ros-executor", daemon=True)
            self.thread.start()
            self.started = True
        except BaseException:
            self.close()
            raise

    def _device_received(self, message):
        data = json.loads(message.data)
        if data['kind'] == 'sample':
            self.device_sample = data
        else:
            if data['kind'] == 'settle':
                self.device_event = '角度偏差超过容差，等待稳定后复读'
            else:
                name = f"J{data['joint']} 回读" if data['kind'] == 'read' else f"寄存器 0x{data['register']:02x} 写入"
                result = data.get('error') or '恢复成功'
                self.device_event = f"{name} 第 {data['attempt']} 次：{result}"
            if data.get('error'):
                self.device_sample = None

    def device_status(self):
        data = self.device_sample
        now = time.monotonic_ns()
        return {'sample': data if data and 0 <= now-data['at'] < 4_000_000_000 else None,
                'event': self.device_event or ''}

    def device_control(self, sid, action, ticket, request_id):
        result = self._call('device', dict(session_id=sid, action=action, request_id=request_id,
                            review_note=ticket, batch_id=str(time.monotonic_ns())))
        if result.request_id != request_id:
            raise BackendError('invalid_upstream', 'device outcome unknown', 503)
        return dict(accepted=result.accepted, reason=result.reason, request_id=request_id)

    def _preview_received(self, message):
        stamp = message.header.stamp
        epoch = stamp.sec + stamp.nanosec / 1e9
        if message.format != "jpeg" or not 0 <= time.time() - epoch <= 2:
            return
        if not 0 < len(message.data) <= 1_000_000:
            return
        current = bytes(message.data)
        if current.startswith(b"\xff\xd8"):
            self.preview = (current, epoch)

    def camera_preview(self):
        preview = self.preview
        if preview is None or not 0 <= time.time() - preview[1] <= 2:
            raise BackendError("camera_unavailable", "camera preview is unavailable", 503)
        return preview[0], datetime.fromtimestamp(preview[1], timezone.utc).isoformat()

    def _motion_received(self, message):
        try:
            display = json.loads(message.data)
            if (display["mode"] in ("real", "dry-run") and display["command_id"] and
                    type(display["stage_started_ns"]) is int):
                self.motion_display = (display, time.monotonic())
        except (ValueError, TypeError, KeyError):
            return

    def current_motion_display(self):
        entry = self.motion_display
        if entry is None:
            return None
        display, received = entry
        stage_ms = max(0, (time.monotonic_ns() - display["stage_started_ns"]) // 1_000_000)
        readback = display["readback"]
        return {
            **display, "stage_ms": stage_ms,
            "stale": time.monotonic() - received > 3,
            "readback_at": datetime.fromtimestamp(
                time.time() + (readback["end_ns"] - time.monotonic_ns()) / 1e9,
                timezone.utc).isoformat(),
        }

    def _call(self, name, fields):
        request_id = fields.get("request_id")
        if not self.started or self.closed or not self.capacity.acquire(blocking=False):
            raise BackendError("coordinator_unavailable", "ROS gateway unavailable; reconcile pending control", 503, request_id)
        future, signal, client = None, Event(), self.clients[name]
        try:
            deadline = time.monotonic() + (18 if name == "device" else self.timeout)
            if not client.wait_for_service(timeout_sec=max(0, deadline - time.monotonic())):
                raise BackendError("coordinator_unavailable", "ROS service unavailable; reconcile pending control", 503, request_id)
            with self.lock:
                if self.closed:
                    raise BackendError("coordinator_unavailable", "ROS gateway shutting down", 503, request_id)
                future = client.call_async(self.types[name].Request(**fields))
                self.pending.add((client, future, signal))
                future.add_done_callback(lambda _: signal.set())
            if not signal.wait(max(0, deadline - time.monotonic())):
                raise BackendError("coordinator_timeout", "ROS wait expired; original request may be accepted", 504, request_id)
            if self.closed or not future.done() or future.cancelled():
                raise BackendError("coordinator_unavailable", "ROS request interrupted; reconcile", 503, request_id)
            result = future.result()
            if result is None:
                raise BackendError("invalid_upstream", "ROS response absent; reconcile", 503, request_id)
            return result
        except BackendError:
            raise
        except Exception:
            raise BackendError("coordinator_unavailable", "ROS call failed; reconcile pending request", 503, request_id) from None
        finally:
            if future is not None:
                with self.lock:
                    registered = (client, future, signal) in self.pending
                    self.pending.discard((client, future, signal))
                    if registered and not future.done():
                        client.remove_pending_request(future)
            self.capacity.release()

    def control(self, request, *, resolve=False):
        fields = request.payload()
        fields["expected_colors"] = list(fields["expected_colors"])
        response = self._call("resolve" if resolve else "control", fields)
        if response.request_id != request.request_id:
            raise BackendError("invalid_upstream", "control response not correlated; reconcile", 503, request.request_id)
        self._response_error(response, request.request_id)
        if resolve and response.resolution not in ("accepted", "rejected"):
            raise BackendError("request_unresolved", "request remains unresolved", 503, request.request_id)
        return {key: getattr(response, key) for key in ("request_id", "accepted", "batch_id", "state", "reason")}

    def request_status(self, request_id, session_id):
        response = self._call("request_status", {"request_id": request_id, "session_id": session_id})
        if response.request_id != request_id or response.resolution not in ("pending", "accepted", "rejected", "unknown", "not_found"):
            raise BackendError("invalid_upstream", "invalid request status", 503, request_id)
        self._response_error(response, request_id)
        result = ({key: getattr(response, key) for key in ("request_id", "accepted", "batch_id", "state", "reason")}
                  if response.resolution in ("accepted", "rejected") else None)
        return {"request_id": request_id, "resolution": response.resolution, "result": result}

    @staticmethod
    def _response_error(response, request_id):
        code = getattr(response, "error_code", "")
        if code:
            status = {"forbidden": 403, "request_conflict": 409, "invalid_request": 422}.get(code, 503)
            raise BackendError(code, response.reason, status, request_id)

    def session(self, action, session_id):
        response = self._call("session", {"action": action, "session_id": session_id})
        if response.session_id != session_id or response.role not in ("controller", "reader"):
            raise BackendError("invalid_upstream", "invalid session response", 503)
        if response.role == "controller":
            try:
                timestamp(response.expires_at)
            except (ValueError, TypeError, AttributeError):
                raise BackendError("invalid_upstream", "invalid session expiry", 503) from None
            if response.heartbeat_interval_ms <= 0:
                raise BackendError("invalid_upstream", "heartbeat configuration absent", 503)
        return {key: getattr(response, key) for key in ("accepted", "session_id", "role", "expires_at", "heartbeat_interval_ms", "reason")}

    def readiness(self):
        response = self._call("readiness", {})
        devices = [{"id": d.id, "ready": d.ready, "checked_at": d.checked_at or None, "reason": d.reason} for d in response.devices]
        if len(devices) != 5 or {d["id"] for d in devices} != set(DEVICES):
            raise BackendError("invalid_upstream", "five device checks required", 503)
        try:
            if response.checked_at:
                timestamp(response.checked_at)
            for device in devices:
                if device["checked_at"]:
                    timestamp(device["checked_at"])
            if response.ready and (not response.checked_at or not response.placement_instructions
                                   or any(not d["ready"] or not d["checked_at"] for d in devices)):
                raise ValueError("readiness evidence missing")
        except (ValueError, TypeError, AttributeError):
            raise BackendError("invalid_upstream", "invalid readiness evidence", 503) from None
        return {"ready": response.ready, "checked_at": response.checked_at or None, "devices": devices,
                "placement_instructions": list(response.placement_instructions)}

    def heartbeat(self, batch_id, session_id):
        response = self._call("heartbeat", {"batch_id": batch_id, "session_id": session_id})
        return {"accepted": response.accepted, "reason": response.reason}

    def close(self):
        if self.closed:
            return
        with self.lock:
            self.closed = True
            for client, future, signal in self.pending:
                if not future.done():
                    client.remove_pending_request(future)
                signal.set()
            self.pending.clear()
        if self.executor and not self.executor.shutdown(timeout_sec=self.timeout):
            raise RuntimeError("ROS executor did not stop within configured deadline")
        if self.thread:
            self.thread.join(timeout=self.timeout)
            if self.thread.is_alive():
                raise RuntimeError("ROS executor thread did not terminate")
        if self.executor and self.node:
            self.executor.remove_node(self.node)
        if self.node:
            self.node.destroy_node()
        if self.context and self.context.ok():
            self.context.shutdown()
