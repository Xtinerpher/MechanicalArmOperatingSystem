"""ROS 2 Action boundary for the known-coordinate motion executor."""

import argparse
from time import monotonic_ns
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from dofbot_info.action import Motion
from dofbot_info.srv import Kinemarics, ScanHold
import rclpy
from rclpy.action import ActionServer, CancelResponse, GoalResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.node import Node
from rclpy.task import Future
from std_msgs.msg import String
from std_srvs.srv import Trigger

from .arm_device import ArmLibActuator, DryRunActuator
from .contracts import PointMm, motion_command_from_goal
from .motion import KinematicsSolution, MotionConfig, MotionExecutor, _MotionFailure, _MotionUnknown
from .scan_safety import CAPTURE_POLICY


class RosKinematicsClient:
    """Call the course kinematics service without blocking a ROS callback."""

    def __init__(
        self,
        node: Node,
        *,
        service_name: str = "kinematics",
        timeout_sec: float = 5.0,
        callback_group=None,
    ):
        self.node = node
        self.client = node.create_client(
            Kinemarics, service_name, callback_group=callback_group
        )
        self.timeout_sec = timeout_sec

    def solve(
        self,
        point_m: tuple[float, float, float],
        *,
        orientation_rpy_rad: tuple[float, float, float],
        current_joints_deg: tuple[float, ...],
    ) -> KinematicsSolution:
        if not self.client.wait_for_service(timeout_sec=self.timeout_sec):
            raise ConnectionError("kinematics service is unavailable")
        # ROS float64 setters reject integers from JSON servo profiles.
        point_m = tuple(map(float, point_m))
        orientation_rpy_rad = tuple(map(float, orientation_rpy_rad))
        current_joints_deg = tuple(map(float, current_joints_deg))
        request = Kinemarics.Request(
            tar_x=point_m[0], tar_y=point_m[1], tar_z=point_m[2],
            roll=orientation_rpy_rad[0], pitch=orientation_rpy_rad[1], yaw=orientation_rpy_rad[2],
            cur_joint1=current_joints_deg[0], cur_joint2=current_joints_deg[1],
            cur_joint3=current_joints_deg[2], cur_joint4=current_joints_deg[3],
            cur_joint5=current_joints_deg[4], cur_joint6=0.0, kin_name="ik",
        )
        future = self.client.call_async(request)
        completed = Event()
        future.add_done_callback(lambda _: completed.set())
        if not completed.wait(timeout=self.timeout_sec):
            self.client.remove_pending_request(future)
            raise TimeoutError("kinematics service request timed out")
        response = future.result()
        joints = tuple(float(value) for value in response.joints)
        return KinematicsSolution(bool(response.success), joints, response.reason)


class MotionActionNode(Node):
    """Expose ``MotionExecutor`` through the generated Motion Action."""

    def __init__(
        self,
        *,
        kinematics=None,
        actuator=None,
        config: MotionConfig | None = None,
        context=None,
        namespace="sorting",
        profile_path=None,
        execution_mode="dry-run",
    ):
        super().__init__("sorting_motion", context=context, namespace=namespace)
        self._motion_group = ReentrantCallbackGroup()
        self.profile_sha256 = ""
        self.execution_mode = str(self.declare_parameter("execution_mode", execution_mode).value)
        if profile_path is not None:
            from .runtime_config import load_motion
            config, self.profile_sha256, _ = load_motion(profile_path, real=self.execution_mode == "real")
        if config is None:
            config = self._config_from_parameters()
        if kinematics is None:
            kinematics = RosKinematicsClient(
                self,
                service_name=str(
                    self.declare_parameter("kinematics_service", "/kinematics").value
                ),
                callback_group=self._motion_group,
            )
        if actuator is None:
            mode = self.execution_mode
            self.execution_mode = mode
            if mode == "dry-run":
                actuator = DryRunActuator(config.observation_joints_deg, config.gripper_open_deg)
            elif mode == "real":
                if profile_path is None:
                    raise ValueError("real mode requires verified current physical configuration")
                actuator = ArmLibActuator(move_duration_ms=1000)
            else:
                raise ValueError("execution_mode must be dry-run or real")
            self.get_logger().info("execution_mode=" + mode)
        self.display_publisher = self.create_publisher(String, "motion_display", 10)
        self.motion_executor = MotionExecutor(
            kinematics, actuator, config,
            telemetry=self.publish_display, guard_scans=self.execution_mode == "real",
        )
        if self.execution_mode == 'real' and self.profile_sha256:
            from dofbot_info.srv import BatchControl
            self.device_pub = self.create_publisher(String, 'device_samples', 30)
            self.create_service(BatchControl, 'service_pose', self.service_pose)
            self.motion_executor.report = self.device_event
            actuator.report = self.device_event
            actuator.stopped = lambda: self.motion_executor._stop_requested
        self.hold_service = self.create_service(ScanHold, "scan_hold", self.hold_scan)
        self._worker_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sorting-motion")
        self.motion_server = ActionServer(
            self,
            Motion,
            "motion",
            self.execute_motion,
            goal_callback=self.accept_goal,
            cancel_callback=lambda _: CancelResponse.REJECT,
            callback_group=self._motion_group,
        )
        self.stop_service = self.create_service(
            Trigger, "motion_stop", self.stop_motion,
            callback_group=self._motion_group,
        )
        self.ready_service = self.create_service(Trigger, "motion_ready", self.readiness,
                                                callback_group=self._motion_group)

    def device_event(self, kind, **data):
        try:
            payload = dict(kind=kind, at=monotonic_ns(), command=self.motion_executor._active_command_id, **data)
            self.device_pub.publish(String(data=json.dumps(payload, allow_nan=False)))
        except Exception as error:
            self.get_logger().warning(str(error))

    def service_pose(self, request, response):
        response.request_id = request.request_id
        try:
            if (request.session_id != self.profile_sha256 or
                    not 0 <= monotonic_ns() - int(request.batch_id) < 4_000_000_000):
                raise ValueError('标定不一致或请求已过期')
            ticket = request.request_id if request.action == 'inspect' else request.review_note
            angles = self.motion_executor.service_pose(request.action, ticket)
            response.reason = json.dumps(angles)
            response.accepted = True
        except Exception as error:
            response.reason = str(error)
        return response

    def readiness(self, request, response):
        try:
            executor = self.motion_executor
            executor.motion_readback()
            response.success = bool(self.profile_sha256)
            response.message = json.dumps({
                "mode": self.execution_mode, "motion_sha256": self.profile_sha256,
                "capture_policy": CAPTURE_POLICY if executor.scan_guard is not None else "",
            })
        except Exception:
            response.success = False
            response.message = "motion readback/configuration unavailable"
        return response

    def publish_display(self, data):
        self.display_publisher.publish(String(data=json.dumps({
            **data, "mode": self.execution_mode,
        }, allow_nan=False)))

    def hold_scan(self, request, response):
        try:
            evidence = self.motion_executor.scan_hold(request)
        except (ValueError, _MotionFailure, _MotionUnknown) as error:
            response.reason = str(error)
        else:
            response.accepted = True
            response.hold_id = evidence["hold_id"]
            response.evidence_json = json.dumps(evidence, allow_nan=False)
        return response

    def accept_goal(self, request):
        executor = self.motion_executor
        with executor._lock:
            guard = executor.scan_guard
            if guard is not None:
                if guard.active is not None or executor.queued_goals or executor._active_command_id:
                    return GoalResponse.REJECT
                executor.queued_goals.add(request.command_id)
        return GoalResponse.ACCEPT

    async def execute_motion(self, goal_handle):
        command = motion_command_from_goal(goal_handle.request)

        def publish(status):
            goal_handle.publish_feedback(Motion.Feedback(**status.as_dict()))

        # The worker completes on a different thread. Bind this future to the
        # node's executor so Humble reschedules the waiting action coroutine.
        result_future = Future(executor=self.executor)
        worker_future = self._worker_pool.submit(
            self.motion_executor.execute, command, feedback=publish
        )

        def finish(worker):
            try:
                result_future.set_result(worker.result())
            except Exception as error:
                result_future.set_exception(error)
            self.executor.wake()

        worker_future.add_done_callback(finish)
        try:
            status = await result_future
        finally:
            with self.motion_executor._lock:
                self.motion_executor.queued_goals.discard(command.command_id)
        result = Motion.Result(**status.as_dict())
        if status.state == "completed":
            goal_handle.succeed()
        else:
            goal_handle.abort()
        return result

    def request_stop(self) -> None:
        """Close admission for later goals; the active sequence is untouched."""
        self.motion_executor.request_stop()

    def stop_motion(self, request, response):
        """Expose the coordinator stop seam without using Action cancellation."""
        self.request_stop()
        response.success = True
        response.message = "new motion goals are blocked; the active sequence is untouched"
        return response

    def destroy_node(self):
        self.motion_executor.request_stop()
        self.motion_server.destroy()
        self._worker_pool.shutdown(wait=True, cancel_futures=True)
        return super().destroy_node()

    def _config_from_parameters(self) -> MotionConfig:
        def required(name):
            value = self.declare_parameter(name).value
            if value is None:
                raise ValueError(f"{name} must be supplied by the measured motion configuration")
            return value

        observation = tuple(required("observation_joints_deg"))
        limits_flat = tuple(required("joint_limits_deg"))
        if len(limits_flat) % 2:
            raise ValueError("joint_limits_deg must contain lower/upper pairs")
        limits = tuple(
            (float(limits_flat[index]), float(limits_flat[index + 1]))
            for index in range(0, len(limits_flat), 2)
        )
        return MotionConfig(
            observation_joints_deg=tuple(float(v) for v in observation),
            bin_joints_deg={name: tuple(float(v) for v in required(f"bin_{name}_joints_deg"))
                            for name in ("harmful", "kitchen", "recyclable", "other")},
            joint_limits_deg=limits,
            observation_tolerance_deg=float(required("observation_tolerance_deg")),
            gripper_open_deg=float(required("gripper_open_deg")),
            gripper_closed_deg=float(required("gripper_closed_deg")),
            orientation_rpy_rad=(0.0, 0.0, 0.0),
            workspace_mm=tuple(float(v) for v in required("workspace_mm")),
            plane_z_mm=float(required("plane_z_mm")),
            plane_tolerance_mm=float(required("plane_tolerance_mm")),
        )



def main(args=None):
    from rclpy.utilities import remove_ros_args
    parser = argparse.ArgumentParser(description="Explicit profile; dry-run by default")
    parser.add_argument("--config", required=True)
    parser.add_argument("--mode", choices=("dry-run", "real"), default="dry-run")
    options = parser.parse_args(remove_ros_args(args=args)[1:])
    rclpy.init(args=args)
    node = None
    executor = None
    try:
        node = MotionActionNode(profile_path=options.config, execution_mode=options.mode)
        from rclpy.executors import MultiThreadedExecutor
        executor = MultiThreadedExecutor(num_threads=3)
        executor.add_node(node)
        executor.spin()
    finally:
        try:
            if node is not None:
                node.destroy_node()
        finally:
            if executor is not None:
                executor.shutdown()
            rclpy.try_shutdown()


if __name__ == "__main__":
    main()
