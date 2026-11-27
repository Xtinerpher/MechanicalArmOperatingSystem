"""Measured timing limits and the motion-side gate for one observation scan."""

from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
from time import monotonic_ns
from uuid import uuid4


@dataclass(frozen=True)
class ScanProfile:
    digest: str
    vision_sha256: str
    motion_sha256: str
    timestamp_source: str
    exposure_before_ns: int
    exposure_after_ns: int
    max_pose_gap_ns: int
    pose_margin_deg: float
    sharpness_min: float
    capture_timeout_s: float
    device: str
    pixel_format: str

    @classmethod
    def load(cls, path):
        content = Path(path).read_bytes()
        data = json.loads(content)
        record = data.get("measurement_record")
        if data.get("verified") is not True or not isinstance(record, str) or not record.strip():
            raise ValueError("scan profile requires verified exposure and pose measurements")
        if data["timestamp_source"] not in ("soe", "eof") or data["pixel_format"] not in ("mjpg", "yuyv"):
            raise ValueError("unsupported V4L2 timestamp source or format")
        device = Path(data["device"])
        if not device.is_absolute() or not str(device).startswith("/dev/"):
            raise ValueError("scan profile requires an absolute camera device under /dev")
        for key in ("vision_sha256", "motion_sha256"):
            value = data[key]
            if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
                raise ValueError(f"invalid {key}")
        for key in ("exposure_before_ns", "exposure_after_ns", "max_pose_gap_ns"):
            if type(data[key]) is not int or not 0 < data[key] < 60_000_000_000:
                raise ValueError(f"invalid measured time bound: {key}")
        for key in ("pose_margin_deg", "sharpness_min", "capture_timeout_s"):
            if not math.isfinite(data[key]) or data[key] <= 0:
                raise ValueError(f"invalid measured limit: {key}")
        return cls(sha256(content).hexdigest(), **{
            key: data[key] for key in cls.__dataclass_fields__ if key != "digest"
        })


def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()


class ObservationHold:
    """Called under the executor state lock, except for hardware sampling."""

    def __init__(self, profile, target, tolerance):
        self.profile = profile
        self.target = target
        self.tolerance = tolerance
        self.origin = boot_id()
        self.observation = None
        self.active = None
        self.ended = None

    def check_pose(self, sample):
        if len(sample["angles_deg"]) != len(self.target) or any(
            abs(actual - expected) + self.profile.pose_margin_deg > self.tolerance
            for actual, expected in zip(sample["angles_deg"], self.target)
        ):
            raise ValueError("servo readback lacks the required observation pose margin")

    def begin(self, request):
        if self.active is not None or self.observation is None:
            raise ValueError("no eligible observation or another scan is holding the pose")
        command, sample = self.observation
        if command != request.observe_command_id:
            raise ValueError("observation command does not match scan")
        self.check_pose(sample)
        confirmed = sample["end_ns"]
        if (not request.batch_id or not request.scan_id or
                request.deadline_ns <= monotonic_ns() or
                monotonic_ns() - sample["start_ns"] >= self.profile.max_pose_gap_ns):
            raise ValueError("observation evidence is too old or scan deadline is invalid")
        self.active = {
            "batch_id": request.batch_id, "scan_id": request.scan_id,
            "observe_command_id": command, "hold_id": uuid4().hex,
            "boot_id": self.origin, "profile_sha256": self.profile.digest,
            "confirmed_ns": confirmed, "deadline_ns": request.deadline_ns,
            "observation": sample,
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

    def frame(self, request):
        hold = self.get(request)
        if (not request.hold_id or not request.stream_id or
                not hold["confirmed_ns"] < request.exposure_start_ns <= request.exposure_end_ns
                < min(monotonic_ns(), hold["deadline_ns"])):
            raise ValueError("exposure is outside the observation hold")
        return hold

    def verify(self, request, sample):
        hold = self.frame(request)
        self.check_pose(sample)
        if (sample["start_ns"] <= request.exposure_end_ns or
                sample["end_ns"] - hold["observation"]["start_ns"] > self.profile.max_pose_gap_ns):
            raise ValueError("servo readback does not cover the exposure interval within the measured gap")
        return {
            **hold, "stream_id": request.stream_id, "frame_sequence": request.frame_sequence,
            "exposure_start_ns": request.exposure_start_ns, "exposure_end_ns": request.exposure_end_ns,
            "after": sample,
        }

    def finish(self, request, *, invalidated=False):
        if self.ended and (request.batch_id, request.scan_id, request.hold_id) == self.ended:
            return {"hold_id": request.hold_id, "invalidated": invalidated}
        if invalidated:
            hold = self.active
            if (hold is None or hold["batch_id"] != request.batch_id or
                    hold["scan_id"] != request.scan_id):
                raise ValueError("scan does not own the observation hold")
        else:
            hold = self.get(request)
        if request.hold_id != hold["hold_id"]:
            raise ValueError("scan hold token required")
        self.ended = (request.batch_id, request.scan_id, request.hold_id)
        self.active = None
        return {"hold_id": request.hold_id, "invalidated": invalidated}


def validate_capture_evidence(metadata, hold):
    if not hold:
        raise ValueError("scan has no authoritative observation hold")
    evidence = metadata["capture_evidence"]
    proof = evidence["selected_frame"]
    if (evidence["observation_hold"] != hold or
            any(proof[key] != value for key, value in hold.items()) or
            metadata["batch_id"] != hold["batch_id"] or metadata["scan_id"] != hold["scan_id"] or
            not proof["stream_id"] or
            not hold["confirmed_ns"] < proof["requested_ns"] < proof["exposure_start_ns"]
            <= proof["exposure_end_ns"] < proof["after"]["start_ns"] <= proof["after"]["end_ns"]
            < hold["deadline_ns"] or proof["sharpness"] < proof["sharpness_min"]):
        raise ValueError("archive exposure, pose or clarity evidence does not match the scan")
