"""Bounded ROS client calls. Timeouts never cause an automatic replay."""

import time

from action_msgs.msg import GoalStatus
from rclpy.action import ActionClient
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node

from dofbot_info.action import Motion
from dofbot_info.srv import BatchControl, BatchStatus, Kinemarics, Scan, ScanHold, SessionHeartbeat


class RequestTimeout(TimeoutError):
    """The request may already have been accepted by the peer."""


class ServiceUnavailable(ConnectionError):
    """The peer was not discovered before the deadline."""


class SortingClient:
    """Own a client node/executor for sequential, bounded request calls."""

    def __init__(self, *, context=None, namespace="sorting"):
        self.node = Node("sorting_client", context=context, namespace=namespace)
        self.executor = SingleThreadedExecutor(context=context)
        self.executor.add_node(self.node)
        self.motion_client = ActionClient(self.node, Motion, "motion")
        self._motion_review_required = False
        self.scan_client = self.node.create_client(Scan, "scan")
        self.hold_client = self.node.create_client(ScanHold, "scan_hold")
        self.kinematics_client = self.node.create_client(Kinemarics, "kinematics")
        self.control_client = self.node.create_client(BatchControl, "batch_control")
        self.status_client = self.node.create_client(BatchStatus, "batch_status")
        self.heartbeat_client = self.node.create_client(SessionHeartbeat, "session_heartbeat")

    def _wait(self, future, deadline):
        self.executor.spin_until_future_complete(
            future, timeout_sec=max(0.0, deadline - time.monotonic()),
        )
        if not future.done():
            raise RequestTimeout("request timed out; query authoritative state before retrying")
        return future.result()

    def motion(self, goal, *, timeout_sec=5.0, feedback_callback=None, submitted_callback=None):
        if self._motion_review_required:
            return Motion.Result(
                command_id=goal.command_id, state="failed", error_code="review_required",
                reason="a previous motion result is unknown; human review is required before new motion",
            )
        deadline = time.monotonic() + timeout_sec
        if not self.motion_client.wait_for_server(timeout_sec=timeout_sec):
            return Motion.Result(
                command_id=goal.command_id, state="failed", error_code="service_unavailable",
                reason="motion action server is unavailable; no goal was submitted",
            )
        try:
            handle = self._wait(self.motion_client.send_goal_async(
                goal, feedback_callback=feedback_callback,
            ), deadline)
            if not handle.accepted:
                return Motion.Result(
                    command_id=goal.command_id, state="failed", error_code="goal_rejected",
                    reason="motion goal was rejected",
                )
            if submitted_callback is not None:
                submitted_callback()
            response = self._wait(handle.get_result_async(), deadline)
            result = response.result
            if (response.status not in (GoalStatus.STATUS_SUCCEEDED, GoalStatus.STATUS_ABORTED)
                    or result.command_id != goal.command_id
                    or result.state not in ("completed", "failed", "unknown")
                    or (result.state == "completed"
                        and response.status != GoalStatus.STATUS_SUCCEEDED)
                    or (result.state in ("failed", "unknown") and not result.reason.strip())):
                self._motion_review_required = True
                return Motion.Result(
                    command_id=goal.command_id, state="unknown", error_code="invalid_result",
                    reason="motion server returned an invalid terminal result",
                )
            if result.state == "unknown":
                self._motion_review_required = True
            return result
        except RequestTimeout as error:
            self._motion_review_required = True
            # Do not send a cancellation or a second goal: execution may have begun.
            # Release Humble's pending requests without reopening motion admission.
            self.motion_client.destroy()
            self.motion_client = ActionClient(self.node, Motion, "motion")
            return Motion.Result(
                command_id=goal.command_id, state="unknown", error_code="timeout",
                reason=str(error),
            )

    def _call(self, client, request, timeout_sec):
        deadline = time.monotonic() + timeout_sec
        if not client.wait_for_service(timeout_sec=timeout_sec):
            raise ServiceUnavailable("service unavailable; no request was submitted")
        future = client.call_async(request)
        try:
            return self._wait(future, deadline)
        finally:
            if not future.done():
                client.remove_pending_request(future)

    def scan(self, request, *, timeout_sec=5.0):
        return self._call(self.scan_client, request, timeout_sec)

    def hold(self, *, timeout_sec, **fields):
        response = self._call(self.hold_client, ScanHold.Request(**fields), timeout_sec)
        if not response.accepted:
            raise ValueError(response.reason or "observation hold rejected")
        import json
        evidence = json.loads(response.evidence_json)
        if evidence["hold_id"] != response.hold_id:
            raise ValueError("uncorrelated observation hold")
        return evidence

    def kinematics(self, request, *, timeout_sec=5.0):
        return self._call(self.kinematics_client, request, timeout_sec)

    def control(self, request, *, timeout_sec=5.0):
        return self._call(self.control_client, request, timeout_sec)

    def status(self, request, *, timeout_sec=5.0):
        return self._call(self.status_client, request, timeout_sec)

    def heartbeat(self, request, *, timeout_sec=5.0):
        return self._call(self.heartbeat_client, request, timeout_sec)

    def close(self):
        self.motion_client.destroy()
        self.executor.remove_node(self.node)
        if not self.executor.shutdown(timeout_sec=5.0):
            raise RuntimeError("sorting client executor did not stop within five seconds")
        self.node.destroy_node()
