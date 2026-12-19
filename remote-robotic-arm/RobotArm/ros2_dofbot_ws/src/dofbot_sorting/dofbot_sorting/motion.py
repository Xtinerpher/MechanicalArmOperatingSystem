"""Known-coordinate motion execution with an injected device boundary.

The executor owns the safety checks that must happen before a servo command is
sent.  It deliberately knows nothing about ``Arm_Lib`` or ROS generated types;
those dependencies are adapted at the boundary by the ROS node.
"""

from contextlib import contextmanager
from dataclasses import dataclass
import math
import time
from threading import Lock
from time import monotonic_ns
from typing import Callable, Mapping, Protocol, Sequence

from .contracts import MotionAction, MotionCommand, MotionState, MotionStatus, PointMm
from .scan_safety import ObservationHold


class KinematicsClient(Protocol):
    def solve(
        self,
        point_m: tuple[float, float, float],
        *,
        orientation_rpy_rad: tuple[float, float, float],
        current_joints_deg: tuple[float, ...],
    ) -> "KinematicsSolution": ...


class Actuator(Protocol):
    """Movement and gripper writes wait for their configured motion interval."""

    def move_pose(self, joints_deg: Sequence[float], gripper_deg: float, duration_ms: int) -> None: ...

    def set_gripper(self, angle_deg: float) -> None: ...

    def read_joints(self) -> Sequence[float]:
        """Return the five arm joints followed by the gripper angle."""
        ...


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
    bin_joints_deg: Mapping[str, tuple[float, ...]]
    joint_limits_deg: tuple[tuple[float, float], ...]
    observation_tolerance_deg: float
    gripper_open_deg: float
    gripper_closed_deg: float
    orientation_rpy_rad: tuple[float, float, float]
    workspace_mm: tuple[float, float, float, float]
    plane_z_mm: float
    plane_tolerance_mm: float
    stage_tolerance_deg: float | None = None

    def __post_init__(self) -> None:
        if len(self.observation_joints_deg) != 5:
            raise ValueError("five observation joints required")
        if len(self.joint_limits_deg) != 5:
            raise ValueError("five measured joint limits required")
        for lower, upper in self.joint_limits_deg:
            if not math.isfinite(lower) or not math.isfinite(upper) or lower > upper:
                raise ValueError("finite ordered joint limits required")
        poses = [self.observation_joints_deg, *self.bin_joints_deg.values()]
        poses += [(self.observation_joints_deg[0], 90, 90, 90, 90)]
        for pose in poses:
            if len(pose) != 5 or any(not math.isfinite(v) or not lo <= v <= hi
                    for v, (lo, hi) in zip(pose, self.joint_limits_deg)):
                raise ValueError("all observation, upright and taught joints must fit limits")
        if not 0 <= self.gripper_open_deg < self.gripper_closed_deg <= 180:
            raise ValueError("gripper requires 0 <= open < closed <= 180")
        if round(self.gripper_open_deg) == round(self.gripper_closed_deg):
            raise ValueError("open and closed angles must produce distinct servo targets")
        if (len(self.orientation_rpy_rad) != 3
                or not all(math.isfinite(v) for v in self.orientation_rpy_rad)):
            raise ValueError("finite orientation required")
        for value in (self.observation_tolerance_deg, self.plane_tolerance_mm):
            if not math.isfinite(value) or value < 0:
                raise ValueError("finite nonnegative tolerances required")
        if self.stage_tolerance_deg is not None and (
            not math.isfinite(self.stage_tolerance_deg) or self.stage_tolerance_deg < 0
        ):
            raise ValueError("stage_tolerance_deg must be finite and nonnegative")
        if not math.isfinite(self.plane_z_mm):
            raise ValueError("physical plane height required")
        if (len(self.workspace_mm) != 4 or not all(math.isfinite(v) for v in self.workspace_mm)
                or self.workspace_mm[0] >= self.workspace_mm[1]
                or self.workspace_mm[2] >= self.workspace_mm[3]):
            raise ValueError("measured workspace bounds required")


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


@contextmanager
def _device_errors(error_code: str):
    try:
        yield
    except _MotionUnknown:
        # Observation also reads joints; preserve that more specific failure.
        raise
    except Exception as error:
        raise _MotionUnknown(error_code, str(error)) from error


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
        *,
        telemetry=None,
        guard_scans: bool = False,
    ) -> None:
        self.kinematics = kinematics
        self.actuator = actuator
        self.config = config
        self._lock = Lock()
        self._io_lock = Lock()
        self.scan_guard = None
        if guard_scans:
            self.scan_guard = ObservationHold(*self._observation_pose())
        self.queued_goals = set()
        self.telemetry = telemetry
        self._sample = None
        self._display = None
        self._results: dict[str, MotionStatus] = {}
        self._stop_requested = False
        self._active_command_id: str | None = None
        self._phase = ""
        self.execution_count = 0
        self.inspection = None
        self.stop_generation = 0
        self.report = lambda *args, **kwargs: None

    def request_stop(self) -> None:
        """Prevent later goals from selecting a new device sequence."""
        with self._lock:
            self.stop_generation += 1
            self._stop_requested = True
            if self.scan_guard is not None:
                self.scan_guard.observation = None

    def scan_hold(self, request):
        guard = self.scan_guard
        if guard is None:
            raise ValueError("real observation hold is unavailable")
        with self._lock:
            if request.operation == "finish":
                return guard.finish(request, invalidated=self._stop_requested)
            if self._stop_requested or self._active_command_id is not None or self.queued_goals:
                raise ValueError("motion stopped, active or queued")
            if request.operation == "begin":
                return guard.begin(request)
            if request.operation == "get":
                return guard.get(request).copy()
            if request.operation != "verify":
                raise ValueError("unsupported observation hold operation")
            guard.check_frame(request)
        try:
            sample = self._read_sample()
            with self._lock:
                if self._stop_requested:
                    raise ValueError("motion stop invalidated the observation hold")
                return guard.verify(request, sample)
        except (_MotionFailure, _MotionUnknown, ValueError):
            self._latch_review()
            raise

    def motion_readback(self):
        with self._lock:
            if (self._stop_requested or self._active_command_id is not None or
                    self.queued_goals or (self.scan_guard and self.scan_guard.active)):
                raise ValueError("motion busy or review gate latched")
            return self._read_sample()

    def service_pose(self, action, ticket):
        """Reserve the same device as a normal motion, even while review is latched."""
        with self._lock:
            if (not ticket or action not in ('inspect', 'recover') or self._active_command_id
                    or self.queued_goals or not self.scan_guard or self.scan_guard.active):
                raise ValueError('设备忙或请求无效')
            prior, self.inspection = self.inspection, None
            generation = self.stop_generation
            if action == 'recover' and (not prior or prior[0] != ticket or
                    time.monotonic() > prior[1] or prior[3] != generation):
                raise ValueError('请重新检测设备')
            self._active_command_id = ticket
            self.scan_guard.observation = None
        try:
            actual = self._read_joints()
            target, tolerance = self._observation_pose()
            if action == 'inspect':
                self.inspection = (ticket, time.monotonic() + 30, actual, generation)
                return actual
            if (abs(actual[5] - target[5]) > tolerance or
                    any(abs(x-y) > tolerance for x,y in zip(actual, prior[2]))):
                raise ValueError('夹爪未打开或姿态已变化，请现场检查')
            if generation != self.stop_generation:
                raise ValueError('已停止')
            self._observe(ticket, None, initial=actual, generation=generation)
            with self._lock:
                if generation != self.stop_generation:
                    raise ValueError('已停止')
                self._stop_requested = False
                self.scan_guard.observation = None
            return self._sample['angles_deg']
        except Exception:
            self._latch_review()
            raise
        finally:
            with self._lock:
                self._active_command_id = None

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
            if self.scan_guard is not None:
                busy = busy or self.scan_guard.active is not None
            if not stopped and not busy:
                self.inspection = None
                self._active_command_id = command.command_id
                self._phase = ""
                self._display = None
                if self.scan_guard is not None:
                    self.scan_guard.observation = None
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
            if self._display is not None:
                self._display.update(state=status.state, reason=status.reason)
                self._publish_display()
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

    def _observation_pose(self) -> tuple[tuple[int, ...], float]:
        target = self._checked_target(
            self.config.observation_joints_deg, self.config.gripper_open_deg,
        )
        return target, min(1.0, self.config.observation_tolerance_deg)

    def _observe(
        self,
        command_id: str,
        feedback: Callable[[MotionStatus], None] | None,
        *, initial=None, generation=None,
    ) -> str:
        actual = self._read_joints() if initial is None else initial
        target, tolerance = self._observation_pose()
        if any(abs(a - b) > tolerance for a, b in zip(actual, target)):
            upright = self._checked_target((target[0], 90, 90, 90, 90), target[5])
            self._pose(command_id, upright, 1000, "returning_to_observe", feedback)
            if generation is not None and generation != self.stop_generation:
                raise ValueError("已停止")
            self._pose(command_id, target, 1000, "returning_to_observe", feedback,
                       tolerance=tolerance)
        with self._lock:
            if self.scan_guard is not None and not self._stop_requested:
                self.scan_guard.observation = (command_id, self._sample)
        return "returning_to_observe"

    def _sort(self, command, feedback) -> str:
        pick = command.pick_mm
        if pick is None or command.bin_id not in self.config.bin_joints_deg:
            raise _MotionFailure("invalid_command", "sort requires a point and taught bin")
        xmin, xmax, ymin, ymax = self.config.workspace_mm
        if (not xmin <= pick.x <= xmax or not ymin <= pick.y <= ymax
                or abs(pick.z - self.config.plane_z_mm) > self.config.plane_tolerance_mm):
            raise _MotionFailure("unsupported_plane", "point outside the verified planar workspace")
        current = self._read_joints()[:5]
        initial_sample = self._sample
        try:
            # tar_z=0 selects the prototype planar solver. It is not physical Z.
            solution = self.kinematics.solve(
                (pick.x / 1000, pick.y / 1000, 0.0),
                orientation_rpy_rad=self.config.orientation_rpy_rad,
                current_joints_deg=current)
        except TimeoutError as error:
            raise _MotionUnknown("kinematics_timeout", str(error)) from error
        except Exception as error:
            raise _MotionUnknown("kinematics_communication", str(error)) from error
        grip = self._check_solution(solution)
        drop = self.config.bin_joints_deg[command.bin_id]
        observe = self.config.observation_joints_deg
        def carry(pose):
            return (pose[0], 80.0, 60.0, 50.0, 90.0)

        opened, closed = self.config.gripper_open_deg, self.config.gripper_closed_deg
        # Same eleven combined six-servo writes as garbage_grap.py in the archive.
        steps = [
            (carry(observe), opened, 1000, "approaching"),
            (carry(grip), opened, 1000, "approaching"),
            (grip, opened, 1400, "gripping"),
            (grip, closed, 800, "gripping"),
            (carry(grip), closed, 1000, "lifting"),
            (carry(drop), closed, 1000, "transferring"),
            (drop, closed, 1400, "releasing"),
            (drop, opened, 800, "releasing"),
            (carry(drop), opened, 1000, "returning_to_observe"),
            (carry(observe), opened, 1000, "returning_to_observe"),
            (observe, opened, 1000, "returning_to_observe"),
        ]
        # Validate the entire path before sending any device command.
        targets = [
            (self._checked_target(joints, gripper), duration, phase)
            for joints, gripper, duration, phase in steps
        ]
        self._display = {
            "command_id": command.command_id, "pick_mm": vars(pick),
            "state": "running", "stage": -1, "stage_started_ns": 0,
            "readback": initial_sample, "readback_stage": -1,
            "gripper_open_deg": opened, "gripper_closed_deg": closed,
            "steps": [{"angles_deg": angles, "duration_ms": duration, "phase": phase}
                      for angles, duration, phase in targets],
        }
        for index, (target, duration, phase) in enumerate(targets):
            self._display.update(stage=index, stage_started_ns=monotonic_ns())
            self._publish_display()
            # Prototype 1.1.0: pick descent, grip, bin descent and final observation.
            check = index + 1 in (3, 4, 7, 11)
            self._pose(command.command_id, target, duration, phase, feedback, check=check,
                       tolerance=self._observation_pose()[1] if index == len(targets)-1 else None)
            if check:
                self._display.update(readback=self._sample, readback_stage=index)
                self._publish_display()
        return "returning_to_observe"

    def _publish_display(self):
        if self.telemetry is not None:
            try:
                self.telemetry(self._display)
            except Exception:
                # Display delivery cannot alter physical execution.
                pass

    def _checked_target(self, joints, gripper):
        target = tuple(round(angle) for angle in (*joints, gripper))
        self._check_current_joints(target[:5])
        return target

    def _pose(self, command_id, target, duration, phase, feedback, *, tolerance=None, check=True):
        self._phase = phase
        self._emit(feedback, MotionStatus(command_id, "running", phase=phase))
        with self._io_lock, _device_errors("device_communication"):
            self.actuator.move_pose(target[:5], target[5], duration)
        if not check:
            return
        actual = self._read_joints()
        if tolerance is None:
            tolerance = self.config.stage_tolerance_deg
        if tolerance is None:
            tolerance = self.config.observation_tolerance_deg
        if any(abs(x-y) > tolerance for x,y in zip(actual, target)):
            self.report('settle', actual=actual, expected=target, tolerance=tolerance)
            time.sleep(0.2)
            actual = self._read_joints()
        for index, (readback, expected) in enumerate(zip(actual, target), start=1):
            if abs(readback - expected) > tolerance:
                raise _MotionFailure(
                    "observation_pose_mismatch",
                    f"servo {index} readback {readback:g} deg did not reach "
                    f"{expected:g} deg within {tolerance:g} deg",
                )

    def _set_gripper(self, angle_deg: float) -> None:
        with self._io_lock, _device_errors("device_communication"):
            self.actuator.set_gripper(angle_deg)

    def _read_joints(self) -> tuple[float, ...]:
        self._sample = self._read_sample()
        return self._sample["angles_deg"]

    def _read_sample(self):
        with self._io_lock, _device_errors("device_readback"):
            started = monotonic_ns()
            values = tuple(float(value) for value in self.actuator.read_joints())
            ended = monotonic_ns()
        if len(values) != 6 or not all(math.isfinite(value) for value in values):
            raise _MotionUnknown("device_readback", "readback must contain six finite servo angles")
        self._check_current_joints(values[:5])
        if not 0 <= values[5] <= 180:
            raise _MotionFailure("joint_limit", "readback gripper is outside its configured limit")
        self.report("sample", angles=values, target=self._observation_pose()[0])
        return {"angles_deg": values, "start_ns": started, "end_ns": ended}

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
