"""Read explicit motion profiles and cross-check camera/plane identity."""

from hashlib import sha256
import json
from pathlib import Path

from .motion import MotionConfig


def load_motion(path, *, real=False):
    content = Path(path).read_bytes()
    data = json.loads(content)
    if data.get("kind") not in ("measured", "synthetic"):
        raise ValueError(
            "motion profile must be measured or synthetic, never source_snapshot"
        )
    if real and (data["kind"] != "measured" or data.get("verified") is not True):
        raise ValueError("real motion requires a verified measured profile")
    fields = dict(data["motion"])
    for key in ("observation_joints_deg", "workspace_mm", "orientation_rpy_rad"):
        fields[key] = tuple(fields[key])
    fields["joint_limits_deg"] = tuple(
        tuple(pair) for pair in fields["joint_limits_deg"]
    )
    fields["bin_joints_deg"] = {
        key: tuple(value) for key, value in fields["bin_joints_deg"].items()
    }
    if set(fields["bin_joints_deg"]) != {"harmful", "kitchen", "recyclable", "other"}:
        raise ValueError("all four taught bin poses required")
    return MotionConfig(**fields), sha256(content).hexdigest(), data


def match_profiles(vision, motion, profile):
    if (
        list(motion.observation_joints_deg) != vision.data["observing_joints_deg"]
        or tuple(motion.workspace_mm) != vision.calibration.workspace_mm
        or motion.plane_z_mm != vision.calibration.z_mm
        or profile.get("vision_config_sha256") != vision.sha256
    ):
        raise ValueError(
            "motion and vision must share observation, workspace, plane and config digest"
        )
