import math
import time

from .garbage_grap import SERVO_READ_GAP_S, validate_joints


class ArmAdapter:
    def __init__(self):
        from Arm_Lib import Arm_Device
        self.device = Arm_Device()

    def read_servo(self, servo_id):
        return self.device.Arm_serial_servo_read(servo_id)

    def move_joints(self, joints, duration_ms):
        if len(joints) != 6:
            raise ValueError("Expected five arm joints and one gripper angle")
        arm_joints = validate_joints(joints[:5])
        gripper = float(joints[5])
        if not math.isfinite(gripper) or not 0 <= gripper <= 180:
            raise ValueError("Gripper angle must be within 0..180 degrees")
        self.device.Arm_serial_servo_write6_array(
            [round(angle) for angle in [*arm_joints, gripper]], int(duration_ms)
        )

    def verify_joints(self, joints, tolerance=5):
        expected = [*validate_joints(joints[:5]), float(joints[5])]
        if not math.isfinite(expected[5]) or not 0 <= expected[5] <= 180:
            return False
        actual = []
        for servo_id in range(1, 7):
            actual.append(self.read_servo(servo_id))
            if servo_id < 6:
                time.sleep(SERVO_READ_GAP_S)
        return all(value is not None and abs(value - target) <= tolerance
                   for value, target in zip(actual, expected))
