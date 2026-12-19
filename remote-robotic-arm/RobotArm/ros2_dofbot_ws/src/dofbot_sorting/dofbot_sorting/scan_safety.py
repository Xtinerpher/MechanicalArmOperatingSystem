"""Bind a fresh scan to before-and-after observation pose readbacks."""

import math
from pathlib import Path
from time import monotonic_ns
from uuid import uuid4


CAPTURE_POLICY = "reopen-and-readback-v1"


def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()


class ObservationHold:
    """Called under the executor state lock, except for hardware sampling."""

    def __init__(self, target, tolerance):
        self.target = target
        self.tolerance = tolerance
        self.origin = boot_id()
        self.observation = None
        self.active = None
        self.pose_check = None
        self.ended = None

    def check_pose(self, sample):
        angles = sample["angles_deg"]
        if len(angles) != len(self.target) or any(
            abs(actual - expected) > self.tolerance
            for actual, expected in zip(angles, self.target)
        ):
            raise ValueError("servo readback is outside the observation pose tolerance")

    def begin(self, request):
        if self.active is not None or self.observation is None:
            raise ValueError("no eligible observation or another scan is holding the pose")
        command, sample = self.observation
        if command != request.observe_command_id:
            raise ValueError("observation command does not match scan")
        self.check_pose(sample)
        if not request.batch_id or not request.scan_id or request.deadline_ns <= monotonic_ns():
            raise ValueError("invalid scan identity or deadline")
        self.active = {
            "batch_id": request.batch_id, "scan_id": request.scan_id,
            "observe_command_id": command, "hold_id": uuid4().hex,
            "boot_id": self.origin, "confirmed_ns": sample["end_ns"],
            "deadline_ns": request.deadline_ns, "observation": sample,
        }
        self.observation = None
        return self.active.copy()

    def get(self, request):
        hold = self.active
        if (hold is None or hold["batch_id"] != request.batch_id or hold["scan_id"] != request.scan_id
                or (request.hold_id and hold["hold_id"] != request.hold_id)):
            raise ValueError("scan does not own the observation hold")
        if monotonic_ns() >= hold["deadline_ns"]:
            raise ValueError("observation hold expired")
        return hold

    def check_frame(self, request):
        hold = self.get(request)
        if (not request.hold_id or self.pose_check is not None
                or not hold["confirmed_ns"] < request.frame_read_ns <= monotonic_ns()):
            raise ValueError("frame read time or verification does not match this observation")
        return hold

    def verify(self, request, sample):
        hold = self.check_frame(request)
        self.check_pose(sample)
        if not request.frame_read_ns < sample["start_ns"] <= sample["end_ns"] < hold["deadline_ns"]:
            raise ValueError("post-capture servo readback is outside the scan interval")
        self.pose_check = {
            "hold_id": hold["hold_id"], "frame_read_ns": request.frame_read_ns, "after": sample,
        }
        return self.pose_check.copy()

    def finish(self, request, *, invalidated=False):
        identity = (request.batch_id, request.scan_id, request.hold_id)
        if self.ended is not None and identity == self.ended[0]:
            return self.ended[1].copy()
        hold = self.active if invalidated else self.get(request)
        if hold is None or identity != (hold["batch_id"], hold["scan_id"], hold["hold_id"]):
            raise ValueError("scan does not own the observation hold")
        result = {
            "hold_id": request.hold_id, "invalidated": invalidated,
            "pose_check": None if invalidated else self.pose_check,
        }
        self.ended = (identity, result)
        self.active = self.pose_check = None
        return result.copy()


def validate_capture_evidence(metadata, verification):
    if not verification or not verification["pose_check"]:
        raise ValueError("scan has no verified post-capture servo readback")
    hold, pose_check = verification["hold"], verification["pose_check"]
    evidence = metadata["capture_evidence"]
    selected = evidence["selected_frame"]
    if (evidence["observation_hold"] != hold or selected["pose_check"] != pose_check
            or metadata["batch_id"] != hold["batch_id"] or metadata["scan_id"] != hold["scan_id"]
            or not hold["confirmed_ns"] < evidence["requested_ns"] < pose_check["frame_read_ns"]
            < pose_check["after"]["start_ns"] <= pose_check["after"]["end_ns"] < hold["deadline_ns"]
            or not math.isfinite(selected["sharpness"]) or not math.isfinite(evidence["sharpness_min"])
            or not 0 < evidence["sharpness_min"] <= selected["sharpness"]):
        raise ValueError("archive does not match the observation, frame or post-capture readback")
