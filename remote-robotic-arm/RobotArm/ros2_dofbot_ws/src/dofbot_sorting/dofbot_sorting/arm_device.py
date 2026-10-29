"""Lazy Arm_Lib adapter used only by the Atlas motion process."""

import math
import time
from typing import Any, Sequence


class ArmLibActuator:
    """Adapt the course ``Arm_Device`` six-servo API to the executor seam.

    Importing this module does not import ``Arm_Lib``.  The driver is loaded
    only when an Atlas process explicitly constructs this adapter.
    """

    def __init__(self, *, arm: Any | None = None, move_duration_ms: int):
        if move_duration_ms <= 0:
            raise ValueError("move_duration_ms must be positive")
        if arm is None:
            import Arm_Lib  # type: ignore[import-not-found]

            arm = Arm_Lib.Arm_Device()
        self.arm = arm
        self.move_duration_ms = move_duration_ms
        self._joints_deg = self.read_joints()
        self._gripper_deg = float(self.arm.Arm_serial_servo_read(6))
        if not math.isfinite(self._gripper_deg):
            raise ValueError("gripper readback must be finite")

    def move_joints(self, joints_deg: Sequence[float]) -> None:
        values = tuple(float(value) for value in joints_deg)
        if len(values) != 5 or not all(math.isfinite(value) for value in values):
            raise ValueError("the actuator requires five finite pose joints")
        self._write_servo_array(values, self._gripper_deg)
        self._joints_deg = values

    def set_gripper(self, angle_deg: float) -> None:
        angle = float(angle_deg)
        if not math.isfinite(angle):
            raise ValueError("gripper angle must be finite")
        self._write_servo_array(self._joints_deg, angle)
        self._gripper_deg = angle

    def _write_servo_array(
        self, joints_deg: Sequence[float], gripper_deg: float
    ) -> None:
        self.arm.Arm_serial_servo_write6_array(
            list(joints_deg) + [gripper_deg], self.move_duration_ms
        )
        # Serial writes return before motion finishes. Keep the worker here
        # for the commanded interval before another phase or pose readback.
        time.sleep(self.move_duration_ms / 1000.0)

    def read_joints(self) -> tuple[float, ...]:
        values = tuple(float(self.arm.Arm_serial_servo_read(index)) for index in range(1, 6))
        if len(values) != 5 or not all(math.isfinite(value) for value in values):
            raise ValueError("servo readback must contain five finite pose joints")
        return values
