"""Exercise generated contracts over DDS using only substitute devices."""

from threading import Event, Thread
import time
import unittest
from uuid import uuid4

try:
    import rclpy
except ModuleNotFoundError as error:
    if error.name != "rclpy":
        raise
    rclpy = None


@unittest.skipIf(rclpy is None, "Humble integration tests run in Docker")
class RosRuntimeTests(unittest.TestCase):
    def setUp(self):
        from rclpy.context import Context
        from rclpy.executors import MultiThreadedExecutor
        from dofbot_sorting.ros_client import SortingClient
        from dofbot_sorting.ros_substitute import SubstituteSortingNode

        self.context = Context()
        rclpy.init(context=self.context)
        self.namespace = "sorting_test_" + uuid4().hex
        self.server = SubstituteSortingNode(
            context=self.context, namespace=self.namespace,
            motion_outcomes={"failed": "failed", "unknown": "unknown"},
            motion_delays={"timed-out": 0.2, "motion-shutdown": 30.0},
            scan_delays={"scan-late": 0.2, "scan-shutdown": 30.0},
        )
        self.executor = MultiThreadedExecutor(num_threads=4, context=self.context)
        self.executor.add_node(self.server)
        self.thread = Thread(target=self.executor.spin)
        self.thread.start()
        self.client = SortingClient(context=self.context, namespace=self.namespace)
        self.addCleanup(self.close_runtime)

    def close_runtime(self):
        self.client.close()
        stopped = Event()
        self.server.stop().add_done_callback(lambda _: stopped.set())
        try:
            self.assertTrue(stopped.wait(timeout=1.0), "pending requests did not stop")
        finally:
            # A failed stop assertion must not leave callbacks or executor threads alive.
            self.executor.wake()
            stopped.wait(timeout=1.0)
            executor_stopped = self.executor.shutdown(timeout_sec=5)
            self.thread.join(timeout=5)
            self.server.destroy_node()
            self.context.shutdown()
        self.assertTrue(executor_stopped, "executor cleanup timed out")
        self.assertFalse(self.thread.is_alive(), "substitute executor did not stop")

    def test_observe_uses_generated_action_and_returns_correlated_feedback(self):
        from dofbot_info.action import Motion

        feedback = []
        result = self.client.motion(
            Motion.Goal(command_id="observe-ros", action="observe"),
            feedback_callback=lambda message: feedback.append(message.feedback),
        )

        self.assertEqual(result.command_id, "observe-ros")
        self.assertEqual(result.state, "completed")
        self.assertEqual([item.state for item in feedback], ["accepted", "running"])
        self.assertTrue(all(item.command_id == "observe-ros" for item in feedback))

    def test_motion_action_node_services_stop_while_worker_waits(self):
        from dofbot_sorting.motion import MotionConfig, PointMm
        from dofbot_sorting.ros_motion import MotionActionNode
        from dofbot_info.action import Motion
        from rclpy.executors import SingleThreadedExecutor
        from std_srvs.srv import Trigger

        moving = Event()
        arrived = Event()

        class FakeActuator:
            pose = (80.0,) * 5 + (20.0,)

            def move_pose(self, joints, gripper_deg, duration_ms):
                moving.set()
                if not arrived.wait(timeout=5.0):
                    raise TimeoutError("test device did not finish moving")
                self.pose = (*joints, gripper_deg)

            def set_gripper(self, angle):
                self.gripper = angle

            def read_joints(self):
                return self.pose

        config = MotionConfig(
            observation_joints_deg=(90.0,) * 5,
            bin_joints_deg={"harmful": (50, 20, 62, 43, 90)},
            workspace_mm=(-100,200,0,400),
            plane_z_mm=30,
            plane_tolerance_mm=1,
            joint_limits_deg=((0.0, 180.0),) * 5,
            observation_tolerance_deg=1.0,
            gripper_open_deg=20.0,
            gripper_closed_deg=130.0,
            orientation_rpy_rad=(0.0, 0.0, 0.0),
        )
        namespace = self.namespace + "_executor"
        node = MotionActionNode(
            context=self.context, namespace=namespace,
            kinematics=object(), actuator=FakeActuator(), config=config,
        )
        executor = SingleThreadedExecutor(context=self.context)
        executor.add_node(node)
        executor_thread = Thread(target=executor.spin)
        executor_thread.start()
        client = self.client.__class__(context=self.context, namespace=namespace)
        stop_client = self.client.node.create_client(Trigger, f"/{namespace}/motion_stop")
        results = []
        motion_thread = Thread(target=lambda: results.append(client.motion(
            Motion.Goal(command_id="executor-observe", action="observe")
        )))
        motion_thread.start()
        try:
            self.assertTrue(moving.wait(timeout=2.0), "device did not start moving")
            self.assertTrue(stop_client.wait_for_service(timeout_sec=1.0))
            stopped = stop_client.call_async(Trigger.Request())
            self.client.executor.spin_until_future_complete(stopped, timeout_sec=1.0)
            self.assertTrue(stopped.done(), "stop service blocked behind device completion")
            self.assertTrue(stopped.result().success)
            self.assertTrue(motion_thread.is_alive(), "motion completed before device arrival")
            arrived.set()
            motion_thread.join(timeout=2.0)
            self.assertFalse(motion_thread.is_alive())
            result = results[0]
            self.assertEqual(result.command_id, "executor-observe")
            self.assertEqual(result.state, "completed")
            blocked = client.motion(Motion.Goal(command_id="after-moving-stop", action="observe"))
            self.assertEqual(blocked.error_code, "stop_requested")
        finally:
            arrived.set()
            motion_thread.join(timeout=5.0)
            client.close()
            stop_client.destroy()
            self.assertTrue(executor.shutdown(timeout_sec=5.0))
            executor_thread.join(timeout=5.0)
            node.destroy_node()
            self.assertFalse(executor_thread.is_alive())

    def test_motion_action_node_executes_sort_sequence_over_dds(self):
        from dofbot_sorting.motion import KinematicsSolution, MotionConfig, PointMm
        from dofbot_sorting.ros_motion import MotionActionNode
        from dofbot_info.action import Motion
        from dofbot_info.msg import PointMm as RosPointMm

        observation_feedback_received = Event()

        class FakeKinematics:
            def solve(self, point_m, *, orientation_rpy_rad, current_joints_deg):
                return KinematicsSolution(True, (90.0,) * 5)

        class FakeActuator:
            def __init__(self):
                self.moves = []
                self.gripper = []

            def move_pose(self, joints, gripper_deg, duration_ms):
                self.moves.append(tuple(joints))
                self.gripper.append(float(gripper_deg))
                if len(self.moves) == 11:
                    # Humble removes feedback callbacks once the result arrives.
                    # Keep this fast substitute active until feedback is consumed.
                    if not observation_feedback_received.wait(timeout=2.0):
                        raise TimeoutError("observation phase feedback was not received")

            def set_gripper(self, angle):
                self.gripper.append(float(angle))

            def read_joints(self):
                if self.moves:
                    return (*self.moves[-1], self.gripper[-1])
                return (90.0,) * 5 + (20.0,)

        config = MotionConfig(
            observation_joints_deg=(90.0,) * 5,
            bin_joints_deg={"harmful": (50, 20, 62, 43, 90)},
            workspace_mm=(-100,200,0,400),
            plane_z_mm=30,
            plane_tolerance_mm=1,
            joint_limits_deg=((0.0, 180.0),) * 5,
            observation_tolerance_deg=1.0,
            gripper_open_deg=20.0,
            gripper_closed_deg=130.0,
            orientation_rpy_rad=(0.0, 0.0, 0.0),
        )
        namespace = self.namespace + "_sort_executor"
        actuator = FakeActuator()
        node = MotionActionNode(
            context=self.context, namespace=namespace,
            kinematics=FakeKinematics(), actuator=actuator, config=config,
        )
        self.executor.add_node(node)
        client = self.client.__class__(context=self.context, namespace=namespace)
        feedback = []

        def receive_feedback(message):
            feedback.append(message.feedback)
            if message.feedback.phase == "returning_to_observe":
                observation_feedback_received.set()

        try:
            result = client.motion(
                Motion.Goal(
                    command_id="executor-sort",
                    action="sort",
                    pick_mm=[RosPointMm(x=10.0, y=20.0, z=30.0)],
                    bin_id="harmful",
                ),
                feedback_callback=receive_feedback,
            )
            self.assertEqual(result.state, "completed")
            phases = [item.phase for item in feedback
                      if item.state == "running" and item.phase]
            self.assertEqual(
                list(dict.fromkeys(phases)),
                ["approaching", "gripping", "lifting", "transferring", "releasing",
                 "returning_to_observe"],
            )
            self.assertTrue(all(item.command_id == "executor-sort" for item in feedback))
            self.assertEqual(len(actuator.moves), 11)
            self.assertEqual(actuator.gripper, [20,20,20,130,130,130,130,20,20,20,20])
        finally:
            client.close()
            self.executor.remove_node(node)
            node.destroy_node()

    def test_motion_action_node_uses_ros_kinematics_without_callback_group_deadlock(self):
        from dofbot_info.action import Motion
        from dofbot_info.srv import Kinemarics
        from dofbot_info.msg import PointMm as RosPointMm
        from dofbot_sorting.motion import MotionConfig, PointMm
        from dofbot_sorting.ros_motion import MotionActionNode
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.node import Node

        class FakeActuator:
            def move_pose(self, joints, gripper_deg, duration_ms):
                self.moves = getattr(self, "moves", [])
                self.moves.append(tuple(joints))
                self.gripper = getattr(self, "gripper", [])
                self.gripper.append(float(gripper_deg))

            def set_gripper(self, angle):
                self.gripper = getattr(self, "gripper", [])
                self.gripper.append(float(angle))

            def read_joints(self):
                if getattr(self, "moves", []):
                    return (*self.moves[-1], self.gripper[-1])
                return (90.0,) * 5 + (20.0,)

        def solve(request, response):
            response.success = request.kin_name == "ik"
            response.reason = "" if response.success else "unexpected kinematics mode"
            response.joints = [90.0] * 5 if response.success else []
            return response

        config = MotionConfig(
            observation_joints_deg=(90.0,) * 5,
            bin_joints_deg={"harmful": (50, 20, 62, 43, 90)},
            workspace_mm=(-100,200,0,400),
            plane_z_mm=30,
            plane_tolerance_mm=1,
            joint_limits_deg=((0.0, 180.0),) * 5,
            observation_tolerance_deg=1.0,
            gripper_open_deg=20.0,
            gripper_closed_deg=130.0,
            orientation_rpy_rad=(0.0, 0.0, 0.0),
        )
        namespace = self.namespace + "_real_kinematics"
        kinematics_node = Node("kinematics_peer", context=self.context)
        kinematics_node.create_service(Kinemarics, "kinematics", solve)
        node = MotionActionNode(
            context=self.context, namespace=namespace,
            actuator=FakeActuator(), config=config,
        )
        executor = SingleThreadedExecutor(context=self.context)
        executor.add_node(kinematics_node)
        executor.add_node(node)
        thread = Thread(target=executor.spin)
        thread.start()
        client = self.client.__class__(context=self.context, namespace=namespace)
        try:
            result = client.motion(
                Motion.Goal(
                    command_id="real-kinematics-sort",
                    action="sort",
                    pick_mm=[RosPointMm(x=10.0, y=20.0, z=30.0)],
                    bin_id="harmful",
                ),
                timeout_sec=2.0,
            )
            self.assertEqual(result.state, "completed")
        finally:
            client.close()
            node.destroy_node()
            kinematics_node.destroy_node()
            executor.shutdown(timeout_sec=5.0)
            thread.join(timeout=5.0)
            self.assertFalse(thread.is_alive())

    def test_motion_stop_service_closes_admission_without_action_cancel(self):
        from dofbot_info.action import Motion
        from dofbot_info.srv import Kinemarics
        from dofbot_sorting.motion import MotionConfig, PointMm
        from dofbot_sorting.ros_motion import MotionActionNode
        from rclpy.node import Node
        from std_srvs.srv import Trigger

        class FakeActuator:
            def move_pose(self, joints, gripper_deg, duration_ms):
                self.moves = getattr(self, "moves", [])
                self.moves.append(tuple(joints))
                self.gripper = getattr(self, "gripper", [])
                self.gripper.append(float(gripper_deg))

            def set_gripper(self, angle):
                self.gripper = getattr(self, "gripper", [])
                self.gripper.append(float(angle))

            def read_joints(self):
                if getattr(self, "moves", []):
                    return (*self.moves[-1], self.gripper[-1])
                return (90.0,) * 5 + (20.0,)

        config = MotionConfig(
            observation_joints_deg=(90.0,) * 5,
            bin_joints_deg={"harmful": (50, 20, 62, 43, 90)},
            workspace_mm=(-100,200,0,400),
            plane_z_mm=30,
            plane_tolerance_mm=1,
            joint_limits_deg=((0.0, 180.0),) * 5,
            observation_tolerance_deg=1.0,
            gripper_open_deg=20.0,
            gripper_closed_deg=130.0,
            orientation_rpy_rad=(0.0, 0.0, 0.0),
        )
        namespace = self.namespace + "_stop_service"
        node = MotionActionNode(
            context=self.context, namespace=namespace,
            kinematics=object(), actuator=FakeActuator(), config=config,
        )
        self.executor.add_node(node)
        stop_client = self.client.node.create_client(
            Trigger, f"/{namespace}/motion_stop"
        )
        motion_client = self.client.__class__(context=self.context, namespace=namespace)
        try:
            self.assertTrue(stop_client.wait_for_service(timeout_sec=1.0))
            stop_response = stop_client.call_async(Trigger.Request())
            self.client.executor.spin_until_future_complete(stop_response, timeout_sec=1.0)
            self.assertTrue(stop_response.done())
            self.assertTrue(stop_response.result().success)
            result = motion_client.motion(
                Motion.Goal(command_id="after-ros-stop", action="observe")
            )
            self.assertEqual(result.state, "failed")
            self.assertEqual(result.error_code, "stop_requested")
        finally:
            motion_client.close()
            stop_client.destroy()
            self.executor.remove_node(node)
            node.destroy_node()

    def test_scan_and_kinematics_services_return_generated_contracts(self):
        from dofbot_info.srv import Kinemarics, Scan

        scan = self.client.scan(Scan.Request(batch_id="batch-1", scan_id="scan-1"))
        self.assertEqual(scan.scan_id, "scan-1")
        self.assertEqual(scan.status, "OK")
        self.assertEqual(len(scan.detections), 1)
        self.assertEqual(scan.detections[0].color, "red")
        self.assertEqual(list(scan.detections[0].bbox_px), [10, 20, 30, 40])
        self.assertEqual(scan.original_image_ref, "substitute://batch-1/scan-1/original")
        self.assertEqual(scan.annotated_image_ref, "substitute://batch-1/scan-1/annotated")
        self.assertEqual(scan.image_space, "substitute-calibration-640x480")

        solution = self.client.kinematics(Kinemarics.Request(kin_name="ik", tar_y=0.2))
        self.assertTrue(solution.success)
        self.assertEqual(solution.reason, "")
        self.assertEqual(solution.joint1, 90.0)
        self.assertEqual(list(solution.joints), [90.0] * 5)

    def test_coordinator_transport_serializes_detection_coordinates(self):
        import json
        from unittest.mock import patch

        from dofbot_sorting.ros_coordinator import RosTransport

        with patch("dofbot_sorting.ros_client.SortingClient", return_value=self.client):
            transport = RosTransport(context=self.context, scan_timeout=5, motion_timeout=5)
        response = transport.scan("batch-1", "scan-1")
        serialized = json.loads(json.dumps(response, allow_nan=False))
        self.assertEqual(serialized["detections"][0]["bbox_px"], [10, 20, 30, 40])

    def test_batch_service_validates_control_and_answers_authoritative_state(self):
        from dofbot_info.srv import BatchControl, BatchStatus, SessionHeartbeat

        started = self.client.control(BatchControl.Request(
            action="start", expected_colors=["red"], session_id="browser-1",
        ))
        self.assertTrue(started.accepted)
        self.assertEqual(started.state, "running")
        self.assertTrue(started.batch_id)
        current = self.client.status(BatchStatus.Request(batch_id=started.batch_id))
        self.assertTrue(current.found)
        self.assertEqual(current.state, "running")
        self.assertEqual(current.expected_colors, ["red"])
        heartbeat = self.client.heartbeat(SessionHeartbeat.Request(
            batch_id=started.batch_id, session_id="browser-1",
        ))
        self.assertTrue(heartbeat.accepted)
        rejected = self.client.control(BatchControl.Request(
            action="close_review", batch_id=started.batch_id, session_id="browser-1",
            review_note="checked by operator",
        ))
        self.assertFalse(rejected.accepted)
        self.assertIn("needs_review", rejected.reason)
        stopped = self.client.control(BatchControl.Request(
            action="stop", batch_id=started.batch_id, session_id="browser-1",
        ))
        self.assertEqual(stopped.state, "stopped")
        self.assertTrue(stopped.accepted)

    def test_missing_service_and_action_have_bounded_explicit_results(self):
        from dofbot_info.action import Motion
        from dofbot_info.srv import Scan
        from dofbot_sorting.ros_client import ServiceUnavailable, SortingClient

        missing = SortingClient(context=self.context, namespace=self.namespace + "_missing")
        try:
            with self.assertRaises(ServiceUnavailable):
                missing.scan(Scan.Request(scan_id="missing"), timeout_sec=0.05)
            result = missing.motion(Motion.Goal(command_id="missing", action="observe"),
                                    timeout_sec=0.05)
            self.assertEqual(result.command_id, "missing")
            self.assertEqual(result.state, "failed")
            self.assertEqual(result.error_code, "service_unavailable")
            self.assertTrue(result.reason)
        finally:
            missing.close()

    def test_motion_callback_failure_returns_unknown_and_blocks_later_goals(self):
        from rclpy.action import ActionServer
        from rclpy.node import Node
        from dofbot_info.action import Motion
        from dofbot_sorting.ros_client import SortingClient

        executed_ids = []

        def fail_execution(goal_handle):
            executed_ids.append(goal_handle.request.command_id)
            raise RuntimeError("simulated peer failure")

        namespace = self.namespace + "_broken"
        node = Node("broken_motion_peer", context=self.context, namespace=namespace)
        action = ActionServer(node, Motion, "motion", fail_execution)
        self.executor.add_node(node)
        client = SortingClient(context=self.context, namespace=namespace)
        try:
            result = client.motion(Motion.Goal(command_id="broken-peer", action="observe"))
            self.assertEqual(result.command_id, "broken-peer")
            self.assertEqual(result.state, "unknown")
            self.assertEqual(result.error_code, "invalid_result")
            self.assertTrue(result.reason)
            blocked = client.motion(Motion.Goal(command_id="after-broken-peer", action="observe"))
            self.assertEqual(blocked.error_code, "review_required")
            self.assertEqual(executed_ids, ["broken-peer"])
        finally:
            client.close()
            self.executor.remove_node(node)
            action.destroy()
            node.destroy_node()

    def test_sort_requires_an_optional_point_and_a_known_bin(self):
        from dofbot_info.action import Motion
        from dofbot_info.msg import PointMm

        for index, points, bin_id in [(1, [], "harmful"),
                                      (2, [PointMm(x=10.0, y=20.0, z=30.0)], "invalid")]:
            result = self.client.motion(Motion.Goal(
                command_id=f"invalid-{index}", action="sort", pick_mm=points, bin_id=bin_id,
            ))
            self.assertEqual(result.state, "failed")
            self.assertEqual(result.error_code, "invalid_command")
        valid = self.client.motion(Motion.Goal(
            command_id="sort-mm", action="sort",
            pick_mm=[PointMm(x=10.0, y=20.0, z=30.0)], bin_id="harmful",
        ))
        self.assertEqual(valid.state, "completed")

    def test_failed_and_duplicate_ids_are_visible_over_dds(self):
        from dofbot_info.action import Motion

        result = self.client.motion(Motion.Goal(command_id="failed", action="observe"))
        self.assertEqual(result.state, "failed")
        self.assertTrue(result.reason)
        duplicate = self.client.motion(Motion.Goal(command_id="failed", action="observe"))
        self.assertEqual(duplicate.command_id, "failed")
        self.assertEqual(duplicate.error_code, "duplicate_command_id")
        self.assertTrue(duplicate.reason)
        self.assertEqual(duplicate.state, "failed")

    def test_timeout_keeps_unknown_and_allows_status_calls_during_execution(self):
        from dofbot_info.action import Motion
        from dofbot_info.srv import BatchStatus, Scan
        from dofbot_sorting.ros_client import RequestTimeout

        # Establish discovery before measuring a result deadline.
        self.client.status(BatchStatus.Request())
        with self.assertRaises(RequestTimeout):
            self.client.scan(Scan.Request(scan_id="scan-late"), timeout_sec=0.05)
        result = self.client.motion(Motion.Goal(command_id="timed-out", action="observe"),
                                    timeout_sec=0.05)
        self.assertEqual(result.state, "unknown")
        self.assertEqual(result.error_code, "timeout")
        self.client.status(BatchStatus.Request(), timeout_sec=0.05)
        duplicate = self.client.motion(Motion.Goal(command_id="timed-out", action="observe"))
        self.assertEqual(duplicate.error_code, "review_required")

    def test_unknown_result_blocks_later_goals_without_submission(self):
        from dofbot_info.action import Motion
        from dofbot_info.srv import BatchStatus

        result = self.client.motion(Motion.Goal(command_id="unknown", action="observe"))

        self.assertEqual(result.state, "unknown")
        self.assertEqual(result.error_code, "substitute_unknown")
        for command_id in ("after-unknown", "unknown"):
            blocked = self.client.motion(Motion.Goal(command_id=command_id, action="observe"))
            self.assertEqual(blocked.command_id, command_id)
            self.assertEqual(blocked.state, "failed")
            self.assertEqual(blocked.error_code, "review_required")
            self.assertTrue(blocked.reason)
        self.client.status(BatchStatus.Request())
        self.assertEqual(self.server.motion_executor.execution_count, 1)

    def test_result_timeout_blocks_new_goals_and_replay_without_submission(self):
        from dofbot_info.action import Motion

        self.assertTrue(self.client.motion_client.wait_for_server(timeout_sec=1.0))
        result = self.client.motion(
            Motion.Goal(command_id="timed-out", action="observe"), timeout_sec=0.05,
        )
        self.assertEqual(result.command_id, "timed-out")
        self.assertEqual(result.state, "unknown")
        self.assertEqual(result.error_code, "timeout")
        self.assertTrue(result.reason)
        self.assertEqual(self.server.motion_executor.execution_count, 1)

        next_result = self.client.motion(
            Motion.Goal(command_id="after-timeout", action="observe"), timeout_sec=1.0,
        )
        self.assertEqual(next_result.command_id, "after-timeout")
        self.assertEqual(next_result.state, "failed")
        self.assertEqual(next_result.error_code, "review_required")
        self.assertTrue(next_result.reason)
        self.assertEqual(self.server.motion_executor.execution_count, 1)

        duplicate = self.client.motion(
            Motion.Goal(command_id="timed-out", action="observe"), timeout_sec=1.0,
        )
        self.assertEqual(duplicate.command_id, "timed-out")
        self.assertEqual(duplicate.error_code, "review_required")
        self.assertTrue(duplicate.reason)
        self.assertEqual(self.server.motion_executor.execution_count, 1)

    def test_acceptance_timeout_stays_blocked_after_late_completion(self):
        from rclpy.action import ActionServer, GoalResponse
        from rclpy.node import Node
        from dofbot_info.action import Motion
        from dofbot_sorting.ros_client import SortingClient

        accepted = Event()
        executed = Event()
        accepted_ids = []
        executed_ids = []
        namespace = self.namespace + "_accept_timeout"

        def accept_goal(goal_request):
            time.sleep(0.2)
            accepted_ids.append(goal_request.command_id)
            accepted.set()
            return GoalResponse.ACCEPT

        def execute_goal(goal_handle):
            executed_ids.append(goal_handle.request.command_id)
            executed.set()
            goal_handle.succeed()
            return Motion.Result(
                command_id=goal_handle.request.command_id,
                state="completed",
                phase="returning_to_observe",
            )

        node = Node("delayed_accept_peer", context=self.context, namespace=namespace)
        action = ActionServer(
            node, Motion, "motion", execute_goal, goal_callback=accept_goal,
        )
        self.executor.add_node(node)
        client = SortingClient(context=self.context, namespace=namespace)
        try:
            self.assertTrue(client.motion_client.wait_for_server(timeout_sec=1.0))
            timed_out = client.motion(
                Motion.Goal(command_id="accept-timeout", action="observe"),
                timeout_sec=0.05,
            )
            self.assertEqual(timed_out.command_id, "accept-timeout")
            self.assertEqual(timed_out.state, "unknown")
            self.assertEqual(timed_out.error_code, "timeout")
            self.assertTrue(timed_out.reason)
            self.assertTrue(accepted.wait(timeout=2.0), "goal was not accepted")
            self.assertTrue(executed.wait(timeout=2.0), "accepted goal was not executed")
            self.assertEqual(accepted_ids, ["accept-timeout"])
            self.assertEqual(executed_ids, ["accept-timeout"])

            next_result = client.motion(
                Motion.Goal(command_id="after-accept-timeout", action="observe"),
                timeout_sec=2.0,
            )
            self.assertEqual(next_result.command_id, "after-accept-timeout")
            self.assertEqual(next_result.state, "failed")
            self.assertEqual(next_result.error_code, "review_required")
            self.assertTrue(next_result.reason)
            duplicate = client.motion(
                Motion.Goal(command_id="accept-timeout", action="observe"),
            )
            self.assertEqual(duplicate.error_code, "review_required")
            self.assertEqual(accepted_ids, ["accept-timeout"])
            self.assertEqual(executed_ids, ["accept-timeout"])
        finally:
            client.close()
            self.executor.remove_node(node)
            action.destroy()
            node.destroy_node()

    def test_pending_requests_stop_without_waiting_for_fixture_delays(self):
        from dofbot_info.action import Motion
        from dofbot_info.srv import Scan
        from dofbot_sorting.ros_client import RequestTimeout

        with self.assertRaises(RequestTimeout):
            self.client.scan(Scan.Request(scan_id="scan-shutdown"), timeout_sec=0.05)
        result = self.client.motion(
            Motion.Goal(command_id="motion-shutdown", action="observe"), timeout_sec=0.05,
        )
        self.assertEqual(result.state, "unknown")
        stopped = Event()
        future = self.server.stop()
        future.add_done_callback(lambda _: stopped.set())
        self.assertTrue(stopped.wait(timeout=1.0), "pending requests did not stop")
        self.assertTrue(future.done())
        self.assertIsNone(future.exception())
        stopped_again = Event()
        self.server.stop().add_done_callback(lambda _: stopped_again.set())
        self.assertTrue(stopped_again.wait(timeout=1.0), "repeated stop did not complete")

    def test_review_close_requires_note_and_retains_it_in_query(self):
        from dofbot_info.srv import BatchControl, BatchStatus
        from dofbot_sorting.ros_client import SortingClient
        from dofbot_sorting.ros_substitute import SubstituteSortingNode

        namespace = self.namespace + "_review"
        server = SubstituteSortingNode(
            context=self.context, namespace=namespace,
            initial_batch_states={"review-fixture": "needs_review"},
        )
        self.executor.add_node(server)
        client = SortingClient(context=self.context, namespace=namespace)
        try:
            request = BatchControl.Request(
                action="close_review", batch_id="review-fixture", session_id="browser",
            )
            self.assertFalse(client.control(request).accepted)
            request.review_note = "checked physical workspace"
            closed = client.control(request)
            self.assertTrue(closed.accepted)
            self.assertEqual(closed.state, "stopped")
            saved = client.status(BatchStatus.Request(batch_id="review-fixture"))
            self.assertEqual(saved.review_note, "checked physical workspace")
        finally:
            client.close()
            self.executor.remove_node(server)
            server.destroy_node()
