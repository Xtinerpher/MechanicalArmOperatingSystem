import json
import math
import time
from pathlib import Path

COLORS = ("red", "green", "blue", "yellow")
# Pause between serial servo reads. Measured on the Atlas with the arm at rest:
# no missing reads in 600 per gap down to 0.005 s, so 0.03 s keeps a wide margin.
SERVO_READ_GAP_S = 0.03


def validate_joints(joints):
    values = list(map(float, joints))
    limits = (180, 180, 180, 180, 270)
    if len(values) != 5 or any(
        not math.isfinite(value) or not 0 <= value <= limit
        for value, limit in zip(values, limits)
    ):
        raise ValueError("Expected five finite arm joint angles within servo limits")
    return values


class GarbageGraspMove:
    def __init__(self, arm, kinematics, bin_poses, observe_joints,
                 open_angle=20, close_angle=133, wait=time.sleep):
        self.arm = arm
        self.kinematics = kinematics
        self.bin_poses = {
            color: validate_joints(pose) for color, pose in bin_poses.items()
        }
        self.observe_joints = validate_joints(observe_joints)
        if not 0 <= open_angle < close_angle <= 180:
            raise ValueError("Expected gripper angles 0 <= open < close <= 180")
        self.open_angle = open_angle
        self.close_angle = close_angle
        self.wait = wait
        self.timings = None  # set to a dict to accumulate seconds per phase

    def _move(self, joints, gripper, duration_ms=1000, *, settle_ms=200, check=True):
        target = list(joints) + [gripper]
        verify = getattr(self.arm, "verify_joints", None) if check else None
        for attempt in range(2):
            self.arm.move_joints(target, duration_ms)
            started = time.monotonic()
            self.wait((duration_ms + settle_ms) / 1000.0)
            self._record("motion_wait", started)
            started = time.monotonic()
            reached = verify is None or verify(target)
            if verify is not None:
                self._record("readback", started)
            if reached:
                return
        raise RuntimeError(
            f"Servo motion did not reach target after {attempt + 1} attempts"
        )

    def _record(self, phase, started):
        if self.timings is not None:
            self.timings[phase] = self.timings.get(phase, 0.0) + time.monotonic() - started

    def observe(self):
        current = []
        for servo_id in range(1, 7):
            current.append(self.arm.read_servo(servo_id))
            self.wait(SERVO_READ_GAP_S)
        if any(value is None or not math.isfinite(value) for value in current):
            raise RuntimeError("Could not read every servo before observation")
        target = self.observe_joints + [self.open_angle]
        # Preserve the calibrated camera view when preview already verified this pose.
        # Servo feedback is quantized; measured observation readings differ by 0-1 deg.
        if all(abs(value - round(expected)) <= 1 for value, expected in zip(current, target)):
            return
        upright = [self.observe_joints[0], 90, 90, 90, 90]
        self._move(upright, self.open_angle)
        self._move(self.observe_joints, self.open_angle)

    def move(self, joints, joints_down):
        pick = validate_joints(joints)
        drop = validate_joints(joints_down)
        # Course block-transfer posture for J2–J4, with the wrist centered.
        carry = [80, 60, 50, 90]
        pick_up = [pick[0], *carry]
        drop_up = [drop[0], *carry]
        observe_up = [self.observe_joints[0], *carry]
        # Lift before rotating the base, then descend at each target.
        # Read servo positions back only where a miss would spoil the grasp or
        # the drop; lift waypoints are free-air moves and are not read back.
        self._move(observe_up, self.open_angle, settle_ms=150, check=False)
        self._move(pick_up, self.open_angle, settle_ms=150, check=False)
        self._move(pick, self.open_angle, 1400)
        self._move(pick, self.close_angle, 800)
        self._move(pick_up, self.close_angle, settle_ms=150, check=False)
        self._move(drop_up, self.close_angle, settle_ms=150, check=False)
        self._move(drop, self.close_angle, 1400)
        self._move(drop, self.open_angle, 800, check=False)
        self._move(drop_up, self.open_angle, settle_ms=150, check=False)
        self._move(observe_up, self.open_angle, settle_ms=150, check=False)
        self._move(self.observe_joints, self.open_angle)

    def arm_run(self, name, joints):
        if name not in COLORS or name not in self.bin_poses:
            raise ValueError(f"No taught drop position for {name}")
        self.move(joints, self.bin_poses[name])

    def sort(self, color, x, y):
        if color not in COLORS or color not in self.bin_poses:
            raise ValueError(f"No taught drop position for {color}")
        self.arm_run(color, self.kinematics.solve(x, y))


def load_bin_poses(path):
    path = Path(path)
    poses = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(poses, dict) or set(poses) - set(COLORS):
        raise ValueError(f"Invalid bin pose configuration: {path}")
    return {color: validate_joints(pose) for color, pose in poses.items()}


def record_bin_pose(arm, color, config_path, joints=None, confirm=input):
    if color not in COLORS:
        raise ValueError(f"Color must be one of {COLORS}")
    if joints is None:
        confirm(
            f"请使用现有控制界面将夹爪移至 {color} 桶上方的安全释放姿态；"
            "保持机械臂控制正常，就位后按回车仅读取角度："
        )
        joints = [arm.read_servo(index) for index in range(1, 6)]
    if any(value is None for value in joints):
        raise RuntimeError(
            "Could not read every arm joint. No bin pose was saved"
        )
    joints = validate_joints(joints)
    path = Path(config_path)
    poses = load_bin_poses(path)
    poses[color] = joints
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(poses, indent=2) + "\n")
    temporary.replace(path)
    return joints
