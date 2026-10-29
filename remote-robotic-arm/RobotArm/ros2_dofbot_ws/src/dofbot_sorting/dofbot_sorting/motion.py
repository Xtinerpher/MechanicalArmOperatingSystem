"""Known-coordinate motion execution with an injected device boundary.

The executor owns the safety checks that must happen before a servo command is
sent.  It deliberately knows nothing about ``Arm_Lib`` or ROS generated types;
those dependencies are adapted at the boundary by the ROS node.
"""

from dataclasses import dataclass
import math
from threading import Lock
from typing import Callable, Mapping, Protocol, Sequence

from .contracts import MotionAction, MotionCommand, MotionState, MotionStatus, PointMm


class KinematicsClient(Protocol):
    def solve(
        self,
        point_m: tuple[float, float, float],
        *,
        orientation_rpy_rad: tuple[float, float, float],
        current_joints_deg: tuple[float, ...],
    ) -> "KinematicsSolution": ...


class Actuator(Protocol):
    def move_joints(self, joints_deg: Sequence[float]) -> None: ...

    def set_gripper(self, angle_deg: float) -> None: ...

    def read_joints(self) -> Sequence[float]: ...


@dataclass(frozen=True)
class KinematicsSolution:
    """Checked result returned by the kinematics adapter, in servo degrees."""

    success: bool
    joints_deg: tuple[float, ...]
    reason: str = ""


@dataclass(frozen=True)
class MotionConfig:
    """Measured, device-specific values required for a motion sequence.

    Values are intentionally required by callers instead of being filled with
    course notebook examples.  The same configuration can be supplied by an
    Atlas launch file or a deterministic substitute test.
    """

    observation_joints_deg: tuple[float, ...]
    bin_points_mm: Mapping[str, PointMm]
    approach_height_mm: float
    lift_height_mm: float
    transfer_height_mm: float
    joint_limits_deg: tuple[tuple[float, float], ...]
    observation_tolerance_deg: float
    gripper_open_deg: float
    gripper_closed_deg: float
    orientation_rpy_rad: tuple[float, float, float]

    def __post_init__(self) -> None:
        if len(self.observation_joints_deg) != 5:
            raise ValueError("observation_joints_deg must contain five pose joints")
        if len(self.joint_limits_deg) != len(self.observation_joints_deg):
            raise ValueError("joint_limits_deg must match observation_joints_deg")
        if len(self.orientation_rpy_rad) != 3:
            raise ValueError("orientation_rpy_rad must contain roll, pitch and yaw")
        if not all(math.isfinite(value) for value in self.observation_joints_deg):
            raise ValueError("observation joints must be finite")
        if not all(math.isfinite(value) for value in self.orientation_rpy_rad):
            raise ValueError("orientation must be finite")
        if self.observation_tolerance_deg < 0 or not math.isfinite(
            self.observation_tolerance_deg
        ):
            raise ValueError("observation tolerance must be finite and non-negative")
        for name, value in (
            ("approach_height_mm", self.approach_height_mm),
            ("lift_height_mm", self.lift_height_mm),
            ("transfer_height_mm", self.transfer_height_mm),
            ("gripper_open_deg", self.gripper_open_deg),
            ("gripper_closed_deg", self.gripper_closed_deg),
        ):
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite")
        for lower, upper in self.joint_limits_deg:
            if not math.isfinite(lower) or not math.isfinite(upper) or lower > upper:
                raise ValueError("joint limits must be finite ordered pairs")
        for value, (lower, upper) in zip(self.observation_joints_deg, self.joint_limits_deg):
            if not lower <= value <= upper:
                raise ValueError("observation joints must be within configured limits")
        if not all(point.is_finite() for point in self.bin_points_mm.values()):
            raise ValueError("bin points must be finite")


class _MotionFailure(Exception):
    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code = code
        self.reason = reason


class _MotionUnknown(Exception):
    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code = code
        self.reason = reason


class MotionExecutor:
    """Execute one observe or known-coordinate sort command at a time.

    A command id is reserved before any device call.  A failed or unknown
    command therefore cannot be replayed by submitting the same id or by
    replacing it with a new id.  ``request_stop`` closes admission for future
    commands; it does not interrupt an already started physical sequence.
    """

    def __init__(
        self,
        kinematics: KinematicsClient,
        actuator: Actuator,
        config: MotionConfig,
    ) -> None:
        self.kinematics = kinematics
        self.actuator = actuator
        self.config = config
        self._lock = Lock()
        self._results: dict[str, MotionStatus] = {}
        self._stop_requested = False
        self._active_command_id: str | None = None
        self._phase = ""
        self.execution_count = 0

    def request_stop(self) -> None:
        """Prevent later goals from selecting a new device sequence."""
        with self._lock:
            self._stop_requested = True

    def status(self, command_id: str) -> MotionStatus | None:
        """Return the authoritative status retained for a command id."""
        with self._lock:
            return self._results.get(command_id)

    def execute(
        self,
        command: MotionCommand,
        *,
        feedback: Callable[[MotionStatus], None] | None = None,
    ) -> MotionStatus:
        if not isinstance(command, MotionCommand):
            raise TypeError("command must be a MotionCommand")

        duplicate = self._reserve(command, feedback)
        if duplicate is not None:
            return duplicate

        invalid_reason = self._validate_command(command)
        if invalid_reason:
            return self._finish(
                command.command_id,
                MotionStatus(
                    command_id=command.command_id,
                    state=MotionState.FAILED.value,
                    error_code="invalid_command",
                    reason=invalid_reason,
                ),
                feedback,
            )
        with self._lock:
            stopped = self._stop_requested
            busy = self._active_command_id is not None
            if not stopped and not busy:
                self._active_command_id = command.command_id
                self._phase = ""
        if stopped:
            return self._finish(
                command.command_id,
                MotionStatus(
                    command_id=command.command_id,
                    state=MotionState.FAILED.value,
                    error_code="stop_requested",
                    reason="stop was requested before this command started",
                ),
                feedback,
            )
        if busy:
            return self._finish(
                command.command_id,
                MotionStatus(
                    command_id=command.command_id,
                    state=MotionState.FAILED.value,
                    error_code="busy",
                    reason="another motion command is already executing",
                ),
                feedback,
            )

        self._emit(
            feedback,
            MotionStatus(command.command_id, MotionState.RUNNING.value),
        )
        with self._lock:
            self.execution_count += 1
        try:
            try:
                if command.action == MotionAction.OBSERVE.value:
                    phase = self._observe(command.command_id, feedback)
                else:
                    phase = self._sort(command, feedback)
                status = MotionStatus(
                    command_id=command.command_id,
                    state=MotionState.COMPLETED.value,
                    phase=phase,
                )
            except _MotionFailure as error:
                self._latch_review()
                status = MotionStatus(
                    command_id=command.command_id,
                    state=MotionState.FAILED.value,
                    phase=self._phase,
                    error_code=error.code,
                    reason=error.reason,
                )
            except _MotionUnknown as error:
                self._latch_review()
                status = MotionStatus(
                    command_id=command.command_id,
                    state=MotionState.UNKNOWN.value,
                    phase=self._phase,
                    error_code=error.code,
                    reason=error.reason,
                )
            return self._finish(command.command_id, status, feedback)
        finally:
            with self._lock:
                self._active_command_id = None

    def _reserve(
        self,
        command: MotionCommand,
        feedback: Callable[[MotionStatus], None] | None,
    ) -> MotionStatus | None:
        if not command.command_id:
            return None
        with self._lock:
            previous = self._results.get(command.command_id)
            if previous is None:
                self._results[command.command_id] = MotionStatus(
                    command_id=command.command_id,
                    state=MotionState.ACCEPTED.value,
                )
                accepted = self._results[command.command_id]
            else:
                state = (MotionState.UNKNOWN.value
                         if previous.state == MotionState.UNKNOWN.value
                         else MotionState.FAILED.value)
                duplicate = MotionStatus(
                    command_id=command.command_id,
                    state=state,
                    error_code="duplicate_command_id",
                    reason="command_id has already been submitted",
                )
                self._emit(feedback, duplicate)
                return duplicate
        self._emit(feedback, accepted)
        return None

    def _finish(
        self,
        command_id: str,
        status: MotionStatus,
        feedback: Callable[[MotionStatus], None] | None,
    ) -> MotionStatus:
        with self._lock:
            self._results[command_id] = status
        self._emit(feedback, status)
        return status

    def _latch_review(self) -> None:
        # Once a sequence has started, every failure requires an explicit
        # human decision before another command can cross the actuator seam.
        with self._lock:
            self._stop_requested = True

    @staticmethod
    def _emit(
        feedback: Callable[[MotionStatus], None] | None,
        status: MotionStatus,
    ) -> None:
        if feedback is None:
            return
        try:
            feedback(status)
        except Exception:
            # Feedback is observational; it cannot change the safety result.
            return

    def _observe(
        self,
        command_id: str,
        feedback: Callable[[MotionStatus], None] | None,
    ) -> str:
        self._move_observation(command_id, feedback)
        return "returning_to_observe"

    def _sort(
        self,
        command: MotionCommand,
        feedback: Callable[[MotionStatus], None] | None,
    ) -> str:
        if command.pick_mm is None:
            raise _MotionFailure("invalid_command", "sort requires a pick_mm point")
        bin_point = self.config.bin_points_mm.get(command.bin_id)
        if bin_point is None:
            raise _MotionFailure("invalid_command", "bin_id has no configured target point")
        try:
            current_joints = self._read_joints()
        except _MotionUnknown:
            raise
        self._check_current_joints(current_joints)

        pick = command.pick_mm
        self._set_gripper(self.config.gripper_open_deg)
        current_joints = self._move_point(
            command.command_id,
            PointMm(pick.x, pick.y, pick.z + self.config.approach_height_mm),
            "approaching",
            current_joints,
            feedback,
        )
        current_joints = self._move_point(
            command.command_id, pick, "gripping", current_joints, feedback
        )
        self._set_gripper(self.config.gripper_closed_deg)
        current_joints = self._move_point(
            command.command_id,
            PointMm(pick.x, pick.y, pick.z + self.config.lift_height_mm),
            "lifting",
            current_joints,
            feedback,
        )
        current_joints = self._move_point(
            command.command_id,
            PointMm(bin_point.x, bin_point.y,
                    bin_point.z + self.config.transfer_height_mm),
            "transferring",
            current_joints,
            feedback,
        )
        self._move_point(command.command_id, bin_point, "releasing", current_joints, feedback)
        self._set_gripper(self.config.gripper_open_deg)
        self._move_observation(command.command_id, feedback)
        return "returning_to_observe"

    def _move_point(
        self,
        command_id: str,
        point_mm: PointMm,
        phase: str,
        current_joints: tuple[float, ...],
        feedback: Callable[[MotionStatus], None] | None,
    ) -> tuple[float, ...]:
        self._phase = phase
        self._emit(feedback, MotionStatus(command_id, MotionState.RUNNING.value, phase=phase))
        point_m = (point_mm.x / 1000.0, point_mm.y / 1000.0, point_mm.z / 1000.0)
        try:
            solution = self.kinematics.solve(
                point_m,
                orientation_rpy_rad=self.config.orientation_rpy_rad,
                current_joints_deg=current_joints,
            )
        except TimeoutError as error:
            raise _MotionUnknown("kinematics_timeout", str(error)) from error
        except (ConnectionError, OSError) as error:
            raise _MotionUnknown("kinematics_communication", str(error)) from error
        except Exception as error:
            raise _MotionUnknown("kinematics_communication", str(error)) from error
        joints = self._check_solution(solution)
        try:
            self.actuator.move_joints(joints)
        except (TimeoutError, ConnectionError, OSError) as error:
            raise _MotionUnknown("device_communication", str(error)) from error
        except Exception as error:
            raise _MotionUnknown("device_communication", str(error)) from error
        return joints

    def _move_observation(
        self,
        command_id: str,
        feedback: Callable[[MotionStatus], None] | None,
    ) -> None:
        phase = "returning_to_observe"
        self._phase = phase
        self._emit(feedback, MotionStatus(command_id, MotionState.RUNNING.value, phase=phase))
        try:
            self.actuator.move_joints(self.config.observation_joints_deg)
            actual = self._read_joints()
        except _MotionUnknown:
            raise
        except (TimeoutError, ConnectionError, OSError) as error:
            raise _MotionUnknown("device_communication", str(error)) from error
        except Exception as error:
            raise _MotionUnknown("device_communication", str(error)) from error
        self._check_current_joints(actual)
        if any(
            abs(actual[index] - expected) > self.config.observation_tolerance_deg
            for index, expected in enumerate(self.config.observation_joints_deg)
        ):
            raise _MotionFailure(
                "observation_pose_mismatch",
                "servo readback did not reach the configured observation pose",
            )

    def _set_gripper(self, angle_deg: float) -> None:
        try:
            self.actuator.set_gripper(angle_deg)
        except (TimeoutError, ConnectionError, OSError) as error:
            raise _MotionUnknown("device_communication", str(error)) from error
        except Exception as error:
            raise _MotionUnknown("device_communication", str(error)) from error

    def _read_joints(self) -> tuple[float, ...]:
        try:
            values = tuple(float(value) for value in self.actuator.read_joints())
        except (TimeoutError, ConnectionError, OSError) as error:
            raise _MotionUnknown("device_readback", str(error)) from error
        except Exception as error:
            raise _MotionUnknown("device_readback", str(error)) from error
        if len(values) != len(self.config.observation_joints_deg) or not all(
            math.isfinite(value) for value in values
        ):
            raise _MotionUnknown("device_readback", "servo readback is invalid")
        return values

    def _check_solution(self, solution: KinematicsSolution) -> tuple[float, ...]:
        if not isinstance(solution, KinematicsSolution):
            raise _MotionFailure(
                "invalid_kinematics_result", "kinematics adapter returned an unknown result"
            )
        if not solution.success:
            if not solution.reason.strip():
                raise _MotionFailure(
                    "invalid_kinematics_result",
                    "failed kinematics response must include a reason",
                )
            raise _MotionFailure(
                "kinematics_failed", solution.reason or "kinematics reported failure"
            )
        try:
            joints = tuple(float(value) for value in solution.joints_deg)
        except (TypeError, ValueError) as error:
            raise _MotionFailure(
                "invalid_kinematics_result", "kinematics returned non-numeric joint values"
            ) from error
        if len(joints) != len(self.config.joint_limits_deg):
            raise _MotionFailure(
                "invalid_kinematics_result", "kinematics returned an unexpected joint count"
            )
        if not all(math.isfinite(value) for value in joints):
            raise _MotionFailure(
                "invalid_kinematics_result", "kinematics returned a non-finite joint value"
            )
        error = self._joint_limit_error(joints, "joint")
        if error:
            raise _MotionFailure("joint_limit", error)
        return joints

    def _check_current_joints(self, joints: tuple[float, ...]) -> None:
        error = self._joint_limit_error(joints, "readback joint")
        if error:
            raise _MotionFailure("joint_limit", error)

    def _joint_limit_error(
        self, joints: tuple[float, ...], label: str
    ) -> str | None:
        for index, (value, (lower, upper)) in enumerate(
            zip(joints, self.config.joint_limits_deg)
        ):
            if not lower <= value <= upper:
                return f"{label} {index + 1} is outside its configured limit"
        return None

    @staticmethod
    def _validate_command(command: MotionCommand) -> str:
        if not command.command_id:
            return "command_id is required"
        if command.action not in (MotionAction.OBSERVE.value, MotionAction.SORT.value):
            return "action must be observe or sort"
        if command.action == MotionAction.OBSERVE.value:
            if command.pick_mm is not None or command.bin_id:
                return "observe does not accept pick_mm or bin_id"
            return ""
        if command.pick_mm is None or not command.pick_mm.is_finite():
            return "sort requires a finite pick_mm point"
        if not command.bin_id:
            return "sort requires a bin_id"
        return ""
