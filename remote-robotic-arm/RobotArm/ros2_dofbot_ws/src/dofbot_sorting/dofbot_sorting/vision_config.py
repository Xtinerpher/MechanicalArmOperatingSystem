"""Load one explicit, versioned camera/model/calibration contract."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from .localization import Calibration, CalibrationError
from .preprocess import checked_homography, validate_size
from .vision import COLORS, validate_threshold


@dataclass(frozen=True)
class VisionConfig:
    calibration: Calibration
    raw_size: tuple[int, int]
    raw_to_image: NDArray[np.float64]
    model_size: tuple[int, int]
    candidate_threshold: float
    nms_iou_threshold: float
    sha256: str
    data: dict[str, Any]

    @classmethod
    def load(cls, path: str | Path) -> "VisionConfig":
        content = Path(path).read_bytes()
        try:
            data = json.loads(content)
            for key in ("device", "camera", "conditions", "raw_image_space"):
                if not isinstance(data[key], str) or not data[key].strip():
                    raise ValueError(f"{key} is required")
            if data["kind"] not in ("synthetic", "measured"):
                raise ValueError("kind must be synthetic or measured")
            if data["classes"] != list(COLORS):
                raise ValueError("classes must be red, green, blue, yellow in that order")
            joints = data["observing_joints_deg"]
            if len(joints) != 5 or not all(np.isfinite(v) and 0 <= v <= 180 for v in joints):
                raise ValueError("observing_joints_deg needs five finite servo angles")
            raw_size, model_size = tuple(data["raw_size"]), tuple(data["model_size"])
            validate_size(raw_size)
            validate_size(model_size)
            validate_threshold(data["candidate_threshold"])
            validate_threshold(data["nms_iou_threshold"])
            board = None
            if "task17_board" in data:
                from dofbot_garbage_yolov5.geometry import BoardCoordinates, TopFaceParallax

                params = dict(data["task17_board"])
                parallax = dict(params.pop("parallax"))
                if (parallax.pop("observation_xy") + [0, 0, 90] != joints
                        or raw_size != (640, 480) or "pixel_to_base" in data):
                    raise CalibrationError("Task 17 camera or observation does not match the fitted board")
                board = BoardCoordinates(**params, parallax=TopFaceParallax(**parallax))
            calibration = Calibration(
                image_space=data["image_space"], image_size=tuple(data["image_size"]),
                version=data["calibration_version"],
                homography=None if board else tuple(tuple(row) for row in data["pixel_to_base"]),
                board=board,
                workspace_mm=tuple(data["workspace_mm"]), z_mm=data["z_mm"],
                unit_scale_to_mm=1000 if board else data["unit_scale_to_mm"],
            )
            checked_homography(data["raw_to_image"])
            return cls(calibration, raw_size, np.asarray(data["raw_to_image"], dtype=np.float64),
                       model_size, data["candidate_threshold"], data["nms_iou_threshold"],
                       sha256(content).hexdigest(), data)
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise CalibrationError(f"invalid vision configuration: {error}") from error
