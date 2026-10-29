"""Pure Python values shared by the no-motion runtime and its substitutes."""

from dataclasses import dataclass
from enum import Enum
import math
from typing import Any, Mapping


class MotionState(str, Enum):
    """Terminal and in-progress states used by the motion Action contract."""

    ACCEPTED = "accepted"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    UNKNOWN = "unknown"


class MotionAction(str, Enum):
    """Supported motion command kinds."""

    OBSERVE = "observe"
    SORT = "sort"


class SubstituteOutcome(str, Enum):
    """Deterministic outcomes used by the no-motion substitute."""

    COMPLETED = "completed"
    FAILED = "failed"
    UNKNOWN = "unknown"
    SERVICE_UNAVAILABLE = "service_unavailable"
    TIMEOUT = "timeout"


@dataclass(frozen=True)
class PointMm:
    """A base-frame pick point expressed in millimetres."""

    x: float
    y: float
    z: float

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "PointMm":
        return cls(float(value["x"]), float(value["y"]), float(value["z"]))

    def is_finite(self) -> bool:
        return all(math.isfinite(value) for value in (self.x, self.y, self.z))


@dataclass(frozen=True)
class MotionCommand:
    """The logical payload carried by the ROS Motion action goal."""

    command_id: str
    action: str
    pick_mm: PointMm | None = None
    bin_id: str = ""

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "MotionCommand":
        pick_value = value.get("pick_mm")
        pick_mm = PointMm.from_mapping(pick_value) if pick_value is not None else None
        return cls(
            command_id=str(value.get("command_id", "")),
            action=str(value.get("action", "")),
            pick_mm=pick_mm,
            bin_id=str(value.get("bin_id", "")),
        )


def motion_command_from_goal(goal: Any) -> MotionCommand:
    """Convert a generated Motion goal at the ROS boundary.

    Keeping this conversion in the pure contract module makes the real and
    substitute Action servers apply the same bounded-point validation.
    """
    point_count = len(goal.pick_mm)
    point = goal.pick_mm[0] if point_count == 1 else None
    return MotionCommand(
        command_id=goal.command_id,
        action=goal.action if point_count <= 1 else "invalid_pick_shape",
        pick_mm=PointMm(point.x, point.y, point.z) if point is not None else None,
        bin_id=goal.bin_id,
    )


@dataclass(frozen=True)
class MotionStatus:
    """A status value returned for a command or reported as action feedback."""

    command_id: str
    state: str
    phase: str = ""
    error_code: str = ""
    reason: str = ""

    def as_dict(self) -> dict[str, str]:
        return {
            "command_id": self.command_id,
            "state": self.state,
            "phase": self.phase,
            "error_code": self.error_code,
            "reason": self.reason,
        }
