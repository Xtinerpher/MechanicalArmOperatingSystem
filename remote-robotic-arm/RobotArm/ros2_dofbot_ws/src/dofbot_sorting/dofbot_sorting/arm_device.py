"""Lazy Arm_Lib adapter used only by the Atlas motion process."""

import errno
import math
import time
from typing import Any, Sequence


class _ServoBus:
    """Arm_Lib 0.0.5 catches even bus exceptions and returns None on success too."""
    def __init__(self, bus, report, stopped):
        self.bus, self.report, self.stopped = bus, report, stopped
        self.sent = False
        self.error = None

    def __getattr__(self, name):
        return getattr(self.bus, name)

    def write_i2c_block_data(self, address, register, data):
        for attempt in range(1, 4):
            try:
                if attempt > 1 and self.stopped():
                    raise RuntimeError('stop during I2C retry')
                self.bus.write_i2c_block_data(address, register, data)
            except Exception as error:
                # 0x1e stages duration only. Never replay a possibly accepted move.
                safe = isinstance(error, OSError) and (error.errno == errno.ENXIO or
                        (register == 0x1e and error.errno in (errno.EIO, errno.EREMOTEIO)))
                retry = safe and attempt < 3
                self.error = error
                self.report('write', register=register, attempt=attempt, retry=retry, error=str(error))
                if not retry:
                    raise
                time.sleep(0.05)
            else:
                self.error = None
                self.sent = register in (*range(0x11, 0x17), 0x1d)
                if attempt > 1:
                    self.report('write', register=register, attempt=attempt, retry=False, error='')
                return


def protect_writes(arm, report, stopped):
    bus = arm.bus = _ServoBus(arm.bus, report, stopped)

    def checked(send):
        def write(*args, **kwargs):
            bus.sent, bus.error = False, None
            result = send(*args, **kwargs)
            if bus.error is not None:
                raise bus.error
            if not bus.sent:
                raise OSError('Arm_Lib did not submit a servo target')
            return result
        return write

    for suffix in ('write', 'write6', 'write6_array'):
        name = 'Arm_serial_servo_' + suffix
        if hasattr(arm, name):
            setattr(arm, name, checked(getattr(arm, name)))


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
        self.report = lambda *args, **kwargs: None
        self.stopped = lambda: False
        if hasattr(arm, 'bus'):
            protect_writes(arm, lambda *a, **kw: self.report(*a, **kw), lambda: self.stopped())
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
            for attempt in range(1, 4):
                try:
                    value = self.arm.Arm_serial_servo_read(index)
                except OSError:
                    value = None
                if value is not None and math.isfinite(value):
                    if attempt > 1:
                        self.report('read', joint=index, attempt=attempt, error='', value=value)
                    break
                self.report('read', joint=index, attempt=attempt, error='invalid readback')
                if attempt == 3:
                    raise ValueError(f'servo {index} did not return a finite angle after 3 attempts')
                time.sleep(0.2)
            values.append(float(value))
            # Match 1.1.0 ArmAdapter.verify_joints: five gaps for six reads.
            if index < 6:
                time.sleep(0.03)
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
