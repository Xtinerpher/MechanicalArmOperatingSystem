"""Coordinator control/storage endpoints; no camera/servo/action implementation.

The coordinator integration supplies verified probes and drives Store's explicit
scan/motion lifecycle hooks. Standalone launch stays unready and sends no motion.
"""

import sqlite3

from .backend_contracts import BackendError, Control


def create_control_node(control, *, context=None, namespace="sorting"):
    from rclpy.node import Node
    from dofbot_info.msg import DeviceReadiness
    from dofbot_info.srv import BatchControl, BatchStatus, ControlRequestStatus, ControlRequestResolve, ControlSession, RuntimeReadiness, SessionHeartbeat
    from .storage import Queries

    class ControlNode(Node):
        def __init__(self):
            super().__init__("sorting_control_storage", context=context, namespace=namespace)
            self.queries = Queries(control.store.path)
            self.create_service(BatchControl, "batch_control", self.on_control)
            self.create_service(BatchStatus, "batch_status", self.on_status)
            self.create_service(ControlRequestStatus, "control_request_status", self.on_request_status)
            self.create_service(ControlRequestResolve, "control_request_resolve", self.on_resolve)
            self.create_service(ControlSession, "control_session", self.on_session)
            self.create_service(RuntimeReadiness, "runtime_readiness", self.on_readiness)
            self.create_service(SessionHeartbeat, "session_heartbeat", self.on_heartbeat)
            if getattr(control.probe, 'mode', None) == 'real':
                from .device_recovery import DeviceRecovery
                from std_msgs.msg import String
                self.device = DeviceRecovery(control)
                self.create_service(BatchControl, 'device_control', self.on_device)
                self.create_subscription(String, 'device_samples', self.on_sample, 30)
            self.faulted = False
            self.create_timer(0.1, self.expire_leases)

        def on_sample(self, msg):
            import json
            data = json.loads(msg.data)
            if data['kind'] != 'sample' or data['command']:
                try:
                    self.device.log(data['kind'], data)
                except sqlite3.Error:
                    self.get_logger().error('device audit write failed')

        def on_device(self, request, response):
            response.request_id = request.request_id
            try:
                if self.faulted:
                    raise ValueError('协调器故障')
                return self.device.run(request)
            except ValueError as error:
                response.reason = str(error)
            except Exception as error:
                self.get_logger().error(str(error))
                response.reason = '设备操作结果未确认，请现场核对，勿重复下发'
            return response

        def expire_leases(self):
            if self.faulted:
                return
            try:
                control.tick()
            except (sqlite3.Error, ValueError):
                self.faulted = True
                self.get_logger().error("storage/lease processing failed; coordinator restart and inspection required")

        @staticmethod
        def fill(response, data):
            for key, value in data.items():
                if hasattr(response, key):
                    setattr(response, key, value)
            return response

        @staticmethod
        def request(request):
            return Control(request.request_id, request.session_id, request.action,
                           tuple(request.expected_colors), request.batch_id, request.review_note)

        def on_control(self, request, response):
            try:
                if self.faulted:
                    return response  # Empty correlation: Web must not treat as a final refusal.
                return self.fill(response, control.control(self.request(request)))
            except sqlite3.Error:
                self.faulted = True
                return response
            except BackendError as error:
                response.request_id, response.error_code, response.reason = request.request_id, error.code, error.reason
                return response
            except ValueError:
                response.request_id, response.error_code, response.reason = request.request_id, "invalid_request", "control fields invalid"
                return response

        def on_request_status(self, request, response):
            response.request_id = request.request_id
            try:
                data = control.request_status(request.request_id, request.session_id)
                response.resolution = data["resolution"]
                response.found = data["resolution"] != "not_found"
                return self.fill(response, data["result"] or {})
            except BackendError:
                response.resolution, response.error_code, response.reason = "unknown", "forbidden", "request belongs to another page"
                return response
            except (sqlite3.Error, ValueError):
                response.resolution = "unknown"
                return response

        def on_resolve(self, request, response):
            response.request_id = request.request_id
            try:
                if self.faulted:
                    response.resolution = "unknown"
                    return response
                result = control.control(self.request(request), resolve=True)
                response.found = True
                response.resolution = "accepted" if result["accepted"] else "rejected"
                response.action = request.action
                return self.fill(response, result)
            except sqlite3.Error:
                self.faulted = True
                response.resolution = "unknown"
                return response
            except BackendError as error:
                response.error_code, response.reason = error.code, error.reason
                response.resolution = "unknown"
                return response
            except ValueError:
                response.error_code, response.reason = "invalid_request", "control fields invalid"
                response.resolution = "unknown"
                return response

        def on_session(self, request, response):
            try:
                if self.faulted:
                    return response
                return self.fill(response, control.session(request.action, request.session_id))
            except sqlite3.Error:
                self.faulted = True
                return response
            except ValueError:
                return response

        def on_heartbeat(self, request, response):
            try:
                if self.faulted:
                    response.reason = "storage unavailable"
                    return response
                return self.fill(response, control.heartbeat(request.batch_id, request.session_id))
            except sqlite3.Error:
                self.faulted = True
                response.reason = "storage unavailable"
                return response
            except ValueError:
                response.reason = "storage unavailable"
                return response

        def on_readiness(self, request, response):
            from .backend_contracts import unavailable_readiness
            data = unavailable_readiness("storage fault; restart required") if self.faulted else control.readiness()
            response.ready = data["ready"]
            response.checked_at = data["checked_at"] or ""
            response.placement_instructions = data["placement_instructions"]
            response.devices = [DeviceReadiness(id=d["id"], ready=d["ready"], checked_at=d["checked_at"] or "", reason=d["reason"]) for d in data["devices"]]
            return response

        def on_status(self, request, response):
            try:
                batch = self.queries.batch(request.batch_id) if request.batch_id else self.queries.current()
                if batch:
                    response.found = True
                    self.fill(response, batch)
                return response
            except (sqlite3.Error, ValueError):
                return response

    return ControlNode()
