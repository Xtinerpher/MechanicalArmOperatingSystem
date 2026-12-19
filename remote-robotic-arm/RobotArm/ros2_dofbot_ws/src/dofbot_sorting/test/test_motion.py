from dataclasses import replace
import math
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from dofbot_sorting.contracts import (
    MotionCommand,
    MotionState,
    PointMm,
    motion_command_from_goal,
)
from dofbot_sorting.arm_device import ArmLibActuator
from dofbot_sorting.motion import (
    KinematicsSolution,
    MotionConfig,
    MotionExecutor,
)


class FakeKinematics:
    def __init__(self, result=None, error=None):
        self.result = result or KinematicsSolution(True, (90.0,) * 5)
        self.error = error
        self.requests = []

    def solve(self, point_m, *, orientation_rpy_rad, current_joints_deg):
        self.requests.append((point_m, orientation_rpy_rad, current_joints_deg))
        if self.error:
            raise self.error
        return self.result


class FakeActuator:
    def __init__(self, fail_on_move=None, readback=None):
        self.fail_on_move = fail_on_move
        self.readback = tuple(readback) if readback is not None else (90.0,) * 5 + (20.0,)
        self.moves = []
        self.gripper = []
        self.reads = 0
        self.poses = []
        self.fixed_readback = readback is not None

    def move_pose(self, joints_deg, gripper_deg, duration_ms):
        if self.fail_on_move == len(self.moves) + 1:
            raise ConnectionError("servo link lost")
        self.moves.append(tuple(joints_deg))
        self.gripper.append(gripper_deg)
        self.poses.append((tuple(joints_deg), gripper_deg, duration_ms))
        if not self.fixed_readback:
            self.readback = (*joints_deg, gripper_deg)

    def set_gripper(self, angle_deg):
        self.gripper.append(float(angle_deg))

    def read_joints(self):
        self.reads += 1
        return self.readback


class FakeArm:
    def __init__(self):
        self.writes = []

    def Arm_serial_servo_read(self, index):
        return 90.0 if index < 6 else 20.0

    def Arm_serial_servo_write6_array(self, values, duration):
        self.writes.append((list(values), duration))


class FakeClock:
    def __init__(self):
        self.elapsed = 0.0

    def sleep(self, seconds):
        self.elapsed += seconds


class DelayedArm:
    """Apply a servo target only after its requested motion interval."""

    def __init__(self, clock, initial_joints):
        self.clock = clock
        self.actual = list(initial_joints) + [20.0]
        self.pending = None
        self.writes = []
        self.overwritten = 0

    def _settle(self):
        if self.pending is not None and self.clock.elapsed >= self.pending[0]:
            self.actual = self.pending[1]
            self.pending = None

    def Arm_serial_servo_read(self, index):
        self._settle()
        return self.actual[index - 1]

    def Arm_serial_servo_write6_array(self, values, duration):
        self._settle()
        if self.pending is not None:
            self.overwritten += 1
        self.writes.append((list(values), duration))
        self.pending = (self.clock.elapsed + duration / 1000.0, list(values))


def motion_config():
    return MotionConfig(
        observation_joints_deg=(90.0,) * 5,
        bin_joints_deg={"harmful": (50, 20, 62, 43, 90)},
        workspace_mm=(-100, 200, 0, 400),
        plane_z_mm=30,
        plane_tolerance_mm=1,
        joint_limits_deg=((0.0, 180.0),) * 5,
        observation_tolerance_deg=1.0,
        gripper_open_deg=20.0,
        gripper_closed_deg=130.0,
        orientation_rpy_rad=(math.pi, 0.0, 0.0),
    )


class MotionExecutorTests(unittest.TestCase):
    def test_ros_goal_conversion_is_shared_and_preserves_units(self):
        goal = SimpleNamespace(
            command_id="goal-1",
            action="sort",
            pick_mm=[SimpleNamespace(x=10.0, y=20.0, z=30.0)],
            bin_id="harmful",
        )

        command = motion_command_from_goal(goal)

        self.assertEqual(
            command,
            MotionCommand("goal-1", "sort", PointMm(10.0, 20.0, 30.0), "harmful"),
        )

    def test_arm_lib_adapter_keeps_gripper_at_the_boundary(self):
        arm = FakeArm()
        actuator = ArmLibActuator(arm=arm, move_duration_ms=700)

        actuator.move_joints((91.0, 92.0, 93.0, 94.0, 95.0))
        actuator.set_gripper(130.0)

        self.assertEqual(arm.writes, [
            ([91.0, 92.0, 93.0, 94.0, 95.0, 20.0], 700),
            ([91.0, 92.0, 93.0, 94.0, 95.0, 130.0], 700),
        ])

    def test_sort_waits_for_servo_and_gripper_targets_before_advancing(self):
        clock = FakeClock()
        arm = DelayedArm(clock, (90.0,) * 5)
        actuator = ArmLibActuator(arm=arm, move_duration_ms=700)
        kinematics = FakeKinematics(KinematicsSolution(True, (100.0,) * 5))
        executor = MotionExecutor(kinematics, actuator, motion_config())

        with patch("time.sleep", side_effect=clock.sleep):
            status = executor.execute(
                MotionCommand("delayed-sort", "sort", PointMm(10.0, 20.0, 30.0), "harmful")
            )

        self.assertEqual(status.state, "completed")
        self.assertEqual(len(arm.writes), 11)
        self.assertEqual(arm.overwritten, 0)
        self.assertIsNone(arm.pending)
        self.assertEqual(arm.actual, [90.0] * 5 + [20.0])
        # 11 moves + settling (13.6 s), plus the initial read and four critical readbacks.
        self.assertAlmostEqual(clock.elapsed, 13.6 + 5 * 5 * 0.03)

    def test_readback_spaces_all_six_servos_without_trailing_delay(self):
        calls = []
        arm = FakeArm()
        def read(index):
            calls.append(index)
            return 90
        arm.Arm_serial_servo_read = read
        with patch("time.sleep", side_effect=calls.append):
            ArmLibActuator(arm=arm, move_duration_ms=700)
        self.assertEqual(calls, [1, .03, 2, .03, 3, .03, 4, .03, 5, .03, 6])

    def test_sort_runs_known_coordinate_sequence_and_converts_mm_to_m(self):
        kinematics = FakeKinematics()
        actuator = FakeActuator()
        phases = []
        executor = MotionExecutor(kinematics, actuator, motion_config())

        status = executor.execute(
            MotionCommand("sort-1", "sort", PointMm(10.0, 20.0, 30.0), "harmful"),
            feedback=phases.append,
        )

        self.assertEqual(status.state, MotionState.COMPLETED.value)
        self.assertEqual(status.phase, "returning_to_observe")
        self.assertEqual(len(kinematics.requests), 1)
        self.assertEqual(kinematics.requests[0][0], (0.01, 0.02, 0.0))
        self.assertEqual(actuator.poses, [
            ((90,80,60,50,90),20,1000), ((90,80,60,50,90),20,1000),
            ((90,90,90,90,90),20,1400), ((90,90,90,90,90),130,800),
            ((90,80,60,50,90),130,1000), ((50,80,60,50,90),130,1000),
            ((50,20,62,43,90),130,1400), ((50,20,62,43,90),20,800),
            ((50,80,60,50,90),20,1000), ((90,80,60,50,90),20,1000),
            ((90,90,90,90,90),20,1000),
        ])

    def test_sort_only_publishes_real_readbacks_at_prototype_checkpoints(self):
        actuator = FakeActuator()
        reads, stages = [], []
        read = actuator.read_joints

        def record_read():
            reads.append(len(actuator.poses))
            return read()

        actuator.read_joints = record_read
        executor = MotionExecutor(FakeKinematics(), actuator, motion_config(),
                                  telemetry=lambda data: stages.append(data['readback_stage']))
        result = executor.execute(MotionCommand('checkpoints', 'sort', PointMm(10, 20, 30), 'harmful'))
        self.assertEqual(result.state, 'completed')
        self.assertEqual(reads, [0, 3, 4, 7, 11])
        self.assertEqual(set(stages), {-1, 2, 3, 6, 10})

    def test_observe_preserves_pose_at_quantized_tolerance(self):
        actuator = FakeActuator(readback=(89, 90, 90, 90, 91, 21))
        executor = MotionExecutor(FakeKinematics(), actuator, motion_config())

        status = executor.execute(MotionCommand("observe-in-place", "observe"))

        self.assertEqual(status.state, "completed")
        self.assertEqual(actuator.poses, [])
        self.assertEqual(actuator.reads, 1)

    def test_observation_hold_checks_fixed_angles_after_frame_read(self):
        config = replace(
            motion_config(), observation_joints_deg=(90.4,) * 5,
            gripper_open_deg=20.4, observation_tolerance_deg=0.75,
        )
        cases = (
            ("within the fixed tolerance", 20.75, 60, None),
            ("gripper outside the fixed tolerance", 20.8, 60, "pose tolerance"),
            ("readback began before the frame was read", 19.5, 49, "scan interval"),
        )
        for name, gripper, after_start, error in cases:
            with (
                self.subTest(name=name),
                patch("dofbot_sorting.scan_safety.boot_id", return_value="boot"),
                patch("dofbot_sorting.motion.monotonic_ns", side_effect=(10, 20, after_start, 63)),
                patch("dofbot_sorting.scan_safety.monotonic_ns",
                      side_effect=(30, 55, 56, 65, 66)),
            ):
                actuator = FakeActuator(readback=(90.0,) * 5 + (19.5,))
                executor = MotionExecutor(FakeKinematics(), actuator, config, guard_scans=True)
                result = executor.execute(MotionCommand("observe", "observe"))
                self.assertEqual(result.state, "completed")
                request = SimpleNamespace(
                    operation="begin", batch_id="batch", scan_id="scan",
                    observe_command_id="observe", deadline_ns=200,
                )
                request.hold_id = executor.scan_hold(request)["hold_id"]
                request.operation, request.frame_read_ns = "verify", 50
                actuator.readback = (90.0,) * 5 + (gripper,)
                if error:
                    with self.assertRaisesRegex(ValueError, error):
                        executor.scan_hold(request)
                    blocked = executor.execute(MotionCommand("next-observe", "observe"))
                    self.assertEqual(blocked.error_code, "stop_requested")
                else:
                    evidence = executor.scan_hold(request)
                    self.assertEqual(evidence["after"]["angles_deg"], actuator.readback)
                self.assertEqual(actuator.poses, [])

    def test_observe_moves_when_only_gripper_is_outside_tolerance(self):
        actuator = FakeActuator()
        actuator.readback = (90.0,) * 5 + (22.0,)
        executor = MotionExecutor(FakeKinematics(), actuator, motion_config())

        status = executor.execute(MotionCommand("observe-1", "observe"))

        self.assertEqual(status.state, MotionState.COMPLETED.value)
        self.assertEqual(status.phase, "returning_to_observe")
        self.assertEqual(actuator.moves, [(90.0,) * 5] * 2)
        self.assertEqual(actuator.reads, 3)

    def test_observe_with_invalid_readback_sends_no_commands(self):
        for readback, code in (
            ((90,) * 5, "device_readback"),
            ((90,) * 5 + (math.nan,), "device_readback"),
            ((90,) * 5 + (181,), "joint_limit"),
        ):
            with self.subTest(readback=readback):
                actuator = FakeActuator(readback=readback)
                executor = MotionExecutor(FakeKinematics(), actuator, motion_config())
                status = executor.execute(MotionCommand("bad-observe", "observe"))
                self.assertEqual(status.error_code, code)
                self.assertEqual(actuator.poses, [])

    def test_observe_must_finish_within_observation_tolerance(self):
        config = replace(motion_config(), stage_tolerance_deg=5.0)
        actuator = FakeActuator(readback=(90,) * 5 + (23,))
        executor = MotionExecutor(FakeKinematics(), actuator, config)
        status = executor.execute(MotionCommand("imprecise-observe", "observe"))
        self.assertEqual(status.error_code, "observation_pose_mismatch")
        self.assertEqual(len(actuator.poses), 2)

    def test_sort_stops_at_gripper_mismatch_without_resending(self):
        clock = FakeClock()
        arm = DelayedArm(clock, (90,) * 5)
        original_read = arm.Arm_serial_servo_read
        with (
            patch("time.sleep", side_effect=clock.sleep),
            patch.object(arm, "Arm_serial_servo_read",
                         side_effect=lambda index: 20 if index == 6 else original_read(index)),
        ):
            actuator = ArmLibActuator(arm=arm, move_duration_ms=700)
            executor = MotionExecutor(
                FakeKinematics(), actuator, replace(motion_config(), stage_tolerance_deg=5.0)
            )
            status = executor.execute(
                MotionCommand("gripper-stuck", "sort", PointMm(10, 20, 30), "harmful")
            )
        self.assertEqual(status.state, "failed")
        self.assertEqual(status.phase, "gripping")
        self.assertIn("servo 6", status.reason)
        self.assertEqual(len(arm.writes), 4)

    def test_rounding_is_checked_before_writing(self):
        actuator = FakeActuator()
        kinematics = FakeKinematics(KinematicsSolution(True, (99.51, 90, 90, 90, 90)))
        config = replace(motion_config(), joint_limits_deg=((0, 99.6),) + ((0, 180),) * 4)
        status = MotionExecutor(kinematics, actuator, config).execute(
            MotionCommand("rounded-outside", "sort", PointMm(10, 20, 30), "harmful")
        )
        self.assertEqual(status.error_code, "joint_limit")
        self.assertEqual(actuator.poses, [])

    def test_readback_compares_with_the_rounded_target(self):
        actuator = FakeActuator()
        kinematics = FakeKinematics(KinematicsSolution(True, (89.6, 31.5, 48.5, 56.4, 88)))
        config = replace(motion_config(), stage_tolerance_deg=0)
        status = MotionExecutor(kinematics, actuator, config).execute(
            MotionCommand("rounded-target", "sort", PointMm(10, 20, 30), "harmful")
        )
        self.assertEqual(status.state, "completed")
        self.assertEqual(actuator.poses[2], ((90, 32, 48, 56, 88), 20, 1400))

    def test_observe_waits_before_reading_a_pose_that_is_still_moving(self):
        clock = FakeClock()
        arm = DelayedArm(clock, (60.0,) * 5)
        actuator = ArmLibActuator(arm=arm, move_duration_ms=700)
        executor = MotionExecutor(FakeKinematics(), actuator, motion_config())

        with patch("time.sleep", side_effect=clock.sleep):
            status = executor.execute(MotionCommand("delayed-observe", "observe"))

        self.assertEqual(status.state, "completed")
        self.assertEqual(arm.actual[:5], [90.0] * 5)
        self.assertIsNone(arm.pending)
        self.assertGreaterEqual(clock.elapsed, 0.7)

    def test_invalid_solution_does_not_drive_the_actuator(self):
        actuator = FakeActuator()
        kinematics = FakeKinematics(KinematicsSolution(False, (), "unreachable"))
        executor = MotionExecutor(kinematics, actuator, motion_config())

        status = executor.execute(
            MotionCommand("bad-ik", "sort", PointMm(10.0, 20.0, 30.0), "harmful")
        )

        self.assertEqual(status.state, MotionState.FAILED.value)
        self.assertEqual(status.error_code, "kinematics_failed")
        self.assertIn("unreachable", status.reason)
        self.assertEqual(actuator.moves, [])

    def test_failed_solution_without_a_reason_is_rejected(self):
        actuator = FakeActuator()
        executor = MotionExecutor(
            FakeKinematics(KinematicsSolution(False, (), "")), actuator, motion_config()
        )

        status = executor.execute(
            MotionCommand("missing-reason", "sort", PointMm(10.0, 20.0, 30.0), "harmful")
        )

        self.assertEqual(status.state, MotionState.FAILED.value)
        self.assertEqual(status.error_code, "invalid_kinematics_result")
        self.assertEqual(actuator.moves, [])

    def test_out_of_range_readback_blocks_kinematics_and_latches_review(self):
        actuator = FakeActuator(readback=(181.0,) + (90.0,) * 4 + (20,))
        kinematics = FakeKinematics()
        executor = MotionExecutor(kinematics, actuator, motion_config())

        status = executor.execute(
            MotionCommand("bad-readback", "sort", PointMm(10.0, 20.0, 30.0), "harmful")
        )

        self.assertEqual(status.error_code, "joint_limit")
        self.assertEqual(kinematics.requests, [])
        later = executor.execute(MotionCommand("after-bad-readback", "observe"))
        self.assertEqual(later.error_code, "stop_requested")
        self.assertEqual(actuator.moves, [])

    def test_invalid_joint_solution_does_not_drive_the_actuator(self):
        actuator = FakeActuator()
        kinematics = FakeKinematics(KinematicsSolution(True, (90.0, 91.0), ""))
        executor = MotionExecutor(kinematics, actuator, motion_config())

        status = executor.execute(
            MotionCommand("bad-joints", "sort", PointMm(10.0, 20.0, 30.0), "harmful")
        )

        self.assertEqual(status.state, MotionState.FAILED.value)
        self.assertEqual(status.error_code, "invalid_kinematics_result")
        self.assertEqual(actuator.moves, [])

    def test_nonfinite_or_out_of_range_solution_does_not_drive(self):
        for result, error_code in (
            (KinematicsSolution(True, (math.nan,) * 5), "invalid_kinematics_result"),
            (KinematicsSolution(True, (181.0,) * 5), "joint_limit"),
        ):
            with self.subTest(error_code=error_code):
                actuator = FakeActuator()
                executor = MotionExecutor(FakeKinematics(result), actuator, motion_config())
                status = executor.execute(
                    MotionCommand(
                        f"bad-{error_code}", "sort", PointMm(10.0, 20.0, 30.0), "harmful"
                    )
                )
                self.assertEqual(status.state, MotionState.FAILED.value)
                self.assertEqual(status.error_code, error_code)
                self.assertEqual(actuator.moves, [])

    def test_device_failure_is_unknown_and_is_not_retried(self):
        actuator = FakeActuator(fail_on_move=2)
        executor = MotionExecutor(FakeKinematics(), actuator, motion_config())
        command = MotionCommand("device-failure", "sort", PointMm(10.0, 20.0, 30.0), "harmful")

        status = executor.execute(command)

        self.assertEqual(status.state, MotionState.UNKNOWN.value)
        self.assertEqual(status.error_code, "device_communication")
        self.assertEqual(len(actuator.moves), 1)
        duplicate = executor.execute(command)
        self.assertEqual(duplicate.state, MotionState.UNKNOWN.value)
        self.assertEqual(duplicate.error_code, "duplicate_command_id")
        self.assertEqual(len(actuator.moves), 1)
        later = executor.execute(MotionCommand("after-device-failure", "observe"))
        self.assertEqual(later.error_code, "stop_requested")
        self.assertEqual(len(actuator.moves), 1)

    def test_device_errors_preserve_their_boundary_and_block_later_motion(self):
        for operation, action, error_code in (
            ("move_pose", "observe", "device_communication"),
            ("move_pose", "sort", "device_communication"),
            ("read_joints", "observe", "device_readback"),
        ):
            for error_type in (TimeoutError, ConnectionError, OSError, RuntimeError):
                with self.subTest(operation=operation, error_type=error_type):
                    actuator = FakeActuator()
                    actuator.readback = (89.0,) * 5 + (25.0,)
                    executor = MotionExecutor(FakeKinematics(), actuator, motion_config())
                    command = MotionCommand("device-error", action)
                    if action == "sort":
                        command = MotionCommand(
                            "device-error", action, PointMm(10.0, 20.0, 30.0), "harmful"
                        )
                    with patch.object(
                        actuator, operation, side_effect=error_type("device unavailable")
                    ):
                        status = executor.execute(command)
                        self.assertEqual(status.state, "unknown")
                        self.assertEqual(status.error_code, error_code)
                        self.assertEqual(status.reason, "device unavailable")
                        later = executor.execute(MotionCommand("after-device-error", "observe"))
                    self.assertEqual(later.error_code, "stop_requested")
                    self.assertEqual(executor.execution_count, 1)

    def test_kinematics_timeout_is_unknown_without_retry(self):
        actuator = FakeActuator()
        executor = MotionExecutor(
            FakeKinematics(error=TimeoutError("kinematics timeout")), actuator, motion_config()
        )

        status = executor.execute(
            MotionCommand("ik-timeout", "sort", PointMm(10.0, 20.0, 30.0), "harmful")
        )

        self.assertEqual(status.state, MotionState.UNKNOWN.value)
        self.assertEqual(status.error_code, "kinematics_timeout")
        self.assertEqual(actuator.moves, [])

    def test_stop_gate_rejects_a_new_command_without_driving(self):
        actuator = FakeActuator()
        executor = MotionExecutor(FakeKinematics(), actuator, motion_config())
        executor.request_stop()

        status = executor.execute(
            MotionCommand("after-stop", "observe"),
        )

        self.assertEqual(status.state, MotionState.FAILED.value)
        self.assertEqual(status.error_code, "stop_requested")
        self.assertEqual(actuator.moves, [])

    def test_duplicate_command_id_is_rejected_before_second_execution(self):
        actuator = FakeActuator()
        actuator.readback = (80.0,) * 5 + (20.0,)
        executor = MotionExecutor(FakeKinematics(), actuator, motion_config())
        command = MotionCommand("same", "observe")

        first = executor.execute(command)
        duplicate = executor.execute(command)

        self.assertEqual(first.state, MotionState.COMPLETED.value)
        self.assertEqual(duplicate.state, MotionState.FAILED.value)
        self.assertEqual(duplicate.error_code, "duplicate_command_id")
        self.assertEqual(len(actuator.moves), 2)

    def test_wrong_plane_is_rejected_before_ik_or_motion(self):
        kinematics, actuator = FakeKinematics(), FakeActuator()
        result = MotionExecutor(kinematics, actuator, motion_config()).execute(
            MotionCommand("wrong-plane", "sort", PointMm(10,20,100), "harmful"))
        self.assertEqual(result.error_code, "unsupported_plane")
        self.assertEqual(kinematics.requests, [])
        self.assertEqual(actuator.moves, [])

    def test_readback_mismatch_stops_at_the_first_stage(self):
        actuator=FakeActuator(readback=(80,)*5 + (20,))
        result=MotionExecutor(FakeKinematics(),actuator,motion_config()).execute(
            MotionCommand("mismatch","observe"))
        self.assertEqual(result.state,"failed")
        self.assertEqual(len(actuator.moves),1)


if __name__ == "__main__":
    unittest.main()
