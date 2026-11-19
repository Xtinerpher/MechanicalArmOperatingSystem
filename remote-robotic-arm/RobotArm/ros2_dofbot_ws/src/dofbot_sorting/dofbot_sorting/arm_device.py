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
        pose = self.read_joints()
        self._joints_deg, self._gripper_deg = pose[:5], pose[5]

    def move_pose(self, joints_deg, gripper_deg, duration_ms):
        values = tuple(float(v) for v in joints_deg)
        if (len(values) != 5 or not all(math.isfinite(v) for v in values)
                or not math.isfinite(gripper_deg) or not 0 <= gripper_deg <= 180
                or type(duration_ms) is not int or duration_ms <= 0):
            raise ValueError("invalid combined servo command")
        target = [round(angle) for angle in (*values, gripper_deg)]
        self.arm.Arm_serial_servo_write6_array(target, duration_ms)
        time.sleep(duration_ms / 1000.0 + 0.2)
        self._joints_deg, self._gripper_deg = tuple(target[:5]), target[5]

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
        values = []
        for index in range(1, 7):
            value = self.arm.Arm_serial_servo_read(index)
            if value is None or not math.isfinite(value):
                raise ValueError(f"servo {index} did not return a finite angle")
            values.append(float(value))
            # Preserve the prototype's spacing between serial readbacks.
            time.sleep(0.12)
        return tuple(values)


class DryRunActuator:
    """Records targets and echoes them; no physical simulation or real readback."""

    def __init__(self, initial_joints, initial_gripper):
        self.joints = tuple(initial_joints)
        self.gripper = initial_gripper
        self.commands = []

    def move_pose(self, joints_deg, gripper_deg, duration_ms):
        self.commands.append((tuple(joints_deg), gripper_deg, duration_ms))
        self.joints = tuple(joints_deg)
        self.gripper = gripper_deg

    def read_joints(self):
        return (*self.joints, self.gripper)
