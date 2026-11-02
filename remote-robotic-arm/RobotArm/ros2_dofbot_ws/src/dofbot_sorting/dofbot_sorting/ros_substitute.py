"""ROS contract harness. All endpoints use substitutes and never load devices."""

from datetime import datetime, timezone
import signal
from threading import Event, Lock
from uuid import uuid4

import rclpy
from rclpy.action import ActionServer, CancelResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.signals import SignalHandlerOptions
from rclpy.task import Future

from dofbot_info.action import Motion
from dofbot_info.msg import Detection
from dofbot_info.srv import BatchControl, BatchStatus, Kinemarics, Scan, SessionHeartbeat

from .contracts import MotionCommand, PointMm
from .substitute import SubstituteMotionExecutor


class SubstituteSortingNode(Node):
    """Expose the motion contract over DDS with no physical executor."""

    def __init__(self, *, context=None, namespace="sorting", motion_outcomes=None,
                 initial_batch_states=None, motion_delays=None, scan_delays=None):
        super().__init__("sorting_substitute", context=context, namespace=namespace)
        self.motion_executor = SubstituteMotionExecutor(outcomes=motion_outcomes)
        self.motion_lock = Lock()
        self.motion_delays = dict(motion_delays or {})
        self.scan_delays = dict(scan_delays or {})
        self.delay_lock = Lock()
        self.pending_delays = set()
        self.stopping = False
        self.stopped = None
        self.group = ReentrantCallbackGroup()
        self.batch_lock = Lock()
        self.batches = {batch_id: {
            "state": state, "session_id": "", "expected_colors": [], "review_note": "",
        } for batch_id, state in (initial_batch_states or {}).items()}
        self.motion_server = ActionServer(
            self, Motion, "motion", self.execute_motion,
            callback_group=self.group,
            cancel_callback=lambda _: CancelResponse.REJECT,
        )
        self.create_service(Scan, "scan", self.scan, callback_group=self.group)
        self.create_service(Kinemarics, "kinematics", self.kinematics,
                            callback_group=self.group)
        self.create_service(BatchControl, "batch_control", self.control)
        self.create_service(BatchStatus, "batch_status", self.status)
        self.create_service(SessionHeartbeat, "session_heartbeat", self.heartbeat)

    def control(self, request, response):
        # This in-memory fixture exercises the wire contract; it never schedules motion.
        if not request.session_id:
            response.reason = "session_id is required"
            return response
        with self.batch_lock:
            if request.action == "start":
                colors = request.expected_colors
                if (not 1 <= len(colors) <= 4 or len(set(colors)) != len(colors)
                        or not set(colors) <= {"red", "green", "blue", "yellow"}):
                    response.reason = "expected_colors must contain one to four different colors"
                elif any(item["state"] in ("running", "stopping", "needs_review")
                         for item in self.batches.values()):
                    response.reason = "an unfinished batch exists"
                elif request.batch_id or request.review_note:
                    response.reason = "start does not accept batch_id or review_note"
                else:
                    response.batch_id = uuid4().hex
                    self.batches[response.batch_id] = {
                        "state": "running", "expected_colors": list(colors),
                        "session_id": request.session_id, "review_note": "",
                    }
            else:
                batch = self.batches.get(request.batch_id)
                response.batch_id = request.batch_id
                if batch is None:
                    response.reason = "batch_id was not found"
                elif request.action == "stop" and batch["state"] in ("running", "stopping"):
                    batch["state"] = "stopped"
                elif request.action == "close_review":
                    if batch["state"] != "needs_review" or not request.review_note.strip():
                        response.reason = "close_review requires needs_review and a nonempty note"
                    else:
                        batch["state"] = "stopped"
                        batch["review_note"] = request.review_note
                else:
                    response.reason = "control action is invalid for this batch state"
            response.accepted = not response.reason
            if response.accepted:
                response.state = self.batches[response.batch_id]["state"]
            return response

    def status(self, request, response):
        with self.batch_lock:
            batch_id = request.batch_id or next(reversed(self.batches), "")
            batch = self.batches.get(batch_id)
            response.found = batch is not None
            if batch is None:
                response.reason = "batch_id was not found"
            else:
                response.batch_id = batch_id
                response.state = batch["state"]
                response.expected_colors = batch["expected_colors"]
                response.review_note = batch["review_note"]
                response.updated_at = datetime.now(timezone.utc).isoformat()
            return response

    def heartbeat(self, request, response):
        batch = self.batches.get(request.batch_id)
        response.accepted = bool(
            batch and request.session_id and request.session_id == batch["session_id"]
            and batch["state"] in ("running", "stopping")
        )
        if not response.accepted:
            response.reason = "no active batch matches this session"
        return response

    async def delay(self, duration):
        def finish():
            with self.delay_lock:
                timer.cancel()
                if not done.done():
                    done.set_result(True)

        with self.delay_lock:
            if self.stopping:
                return False
            if duration <= 0:
                return True
            done = Future(executor=self.executor)
            timer = self.create_timer(duration, finish, callback_group=self.group)
            self.pending_delays.add(done)

        try:
            return await done
        finally:
            self.destroy_timer(timer)
            with self.delay_lock:
                self.pending_delays.remove(done)
                if self.stopping and not self.pending_delays:
                    self.stopped.set_result(None)

    def stop(self):
        """Settle fixture delays; wait for this future before stopping the executor."""
        with self.delay_lock:
            if self.stopped is None:
                self.stopped = Future(executor=self.executor)
            self.stopping = True
            for done in self.pending_delays:
                if not done.done():
                    done.set_result(False)
            if not self.pending_delays:
                self.stopped.set_result(None)
            executor = self.executor
        if executor is not None:
            executor.wake()
        return self.stopped

    async def scan(self, request, response):
        response.scan_id = request.scan_id
        if not await self.delay(self.scan_delays.get(request.scan_id, 0.0)):
            response.status = "CAPTURE_ERROR"
            response.reason = "substitute stopped before scan completed"
            return response
        response.status = "OK"
        response.detections = [Detection(
            detection_id="candidate-1", color="red", bbox_px=[10, 20, 30, 40], score=0.9,
        )]
        response.image_space = "substitute-calibration-640x480"
        response.model_version = "substitute-model-v1"
        prefix = f"substitute://{request.batch_id}/{request.scan_id}"
        response.original_image_ref = prefix + "/original"
        response.annotated_image_ref = prefix + "/annotated"
        return response

    def kinematics(self, request, response):
        response.success = request.kin_name in ("ik", "fk")
        if not response.success:
            response.reason = "substitute supports only ik and fk"
            return response
        for index in range(1, 6):
            setattr(response, f"joint{index}", 90.0)
        response.joints = [90.0] * 5
        return response

    async def execute_motion(self, goal_handle):
        request = goal_handle.request
        pick = request.pick_mm[0] if request.pick_mm else None
        command = MotionCommand(
            command_id=request.command_id,
            action=request.action,
            pick_mm=PointMm(pick.x, pick.y, pick.z) if pick is not None else None,
            bin_id=request.bin_id,
        )
        for state in ("accepted", "running"):
            goal_handle.publish_feedback(Motion.Feedback(
                command_id=command.command_id, state=state,
            ))
        with self.motion_lock:
            status = self.motion_executor.submit(command)
        if status.error_code != "duplicate_command_id":
            if not await self.delay(self.motion_delays.get(command.command_id, 0.0)):
                goal_handle.abort()
                return Motion.Result(
                    command_id=command.command_id, state="unknown", error_code="shutdown",
                    reason="substitute stopped before motion result was available",
                )
        result = Motion.Result(**status.as_dict())
        if result.state == "completed":
            goal_handle.succeed()
        else:
            goal_handle.abort()
        return result

    def destroy_node(self):
        self.motion_server.destroy()
        return super().destroy_node()


def main(args=None):
    # Keep DDS alive after SIGINT/SIGTERM so delayed callbacks can settle first.
    rclpy.init(args=args, signal_handler_options=SignalHandlerOptions.NO)
    node = SubstituteSortingNode()
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    stop_requested = Event()

    def request_stop(signum, frame):
        stop_requested.set()

    previous_handlers = {signum: signal.signal(signum, request_stop)
                         for signum in (signal.SIGINT, signal.SIGTERM)}
    try:
        while not stop_requested.is_set():
            executor.spin_once(timeout_sec=0.1)
    finally:
        try:
            drained = node.stop()
            executor.spin_until_future_complete(drained, timeout_sec=5.0)
            if not drained.done():
                raise RuntimeError("substitute requests did not stop within five seconds")
        finally:
            stopped = executor.shutdown(timeout_sec=5.0)
            node.destroy_node()
            rclpy.try_shutdown()
            for signum, handler in previous_handlers.items():
                signal.signal(signum, handler)
            if not stopped:
                raise RuntimeError("substitute executor did not stop within five seconds")


if __name__ == "__main__":
    main()
