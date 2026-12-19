"""YOLOv5 candidate parsing and one traceable scan without motion access."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from hashlib import sha256
import math
from threading import Lock
from time import monotonic_ns, perf_counter
from typing import Any, TYPE_CHECKING

import cv2
import numpy as np

from .images import FileImageStore
from .preprocess import (Image, LetterboxTransform, PreprocessError, Tensor,
                         prepare_image, rectify_image, validate_image)

if TYPE_CHECKING:
    from .vision_config import VisionConfig


COLORS = ("red", "green", "blue", "yellow")


class ScanStatus(str, Enum):
    OK = "OK"
    CAPTURE_ERROR = "CAPTURE_ERROR"
    INFERENCE_ERROR = "INFERENCE_ERROR"
    IMAGE_SAVE_ERROR = "IMAGE_SAVE_ERROR"


class InferenceOutputError(ValueError):
    """Malformed output must never masquerade as an empty scene."""


def validate_threshold(value: float) -> None:
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("threshold must be finite and in [0,1]")


@dataclass(frozen=True)
class DetectionCandidate:
    detection_id: str
    color: str
    bbox_px: tuple[int, int, int, int]
    score: float

    def is_reliable(self, threshold: float) -> bool:
        validate_threshold(threshold)
        return self.score >= threshold


def parse_candidates(raw: Tensor, transform: LetterboxTransform, *,
                     candidate_threshold: float = 0.1,
                     nms_iou_threshold: float = 0.45) -> list[DetectionCandidate]:
    """Decode exactly [1,N,9] float32 xywh/objectness/four class probabilities."""
    validate_threshold(candidate_threshold)
    validate_threshold(nms_iou_threshold)
    if (not isinstance(raw, np.ndarray) or raw.dtype != np.float32
            or raw.ndim != 3 or raw.shape[0] != 1 or raw.shape[2] != 9):
        raise InferenceOutputError("expected float32 predictions with shape [1,N,9]")
    rows = raw[0]
    if (not np.isfinite(rows).all() or np.any(rows[:, 2:4] <= 0)
            or np.any(rows[:, 4:] < 0) or np.any(rows[:, 4:] > 1)):
        raise InferenceOutputError("non-finite output, nonpositive size or invalid probability")
    classes = np.argmax(rows[:, 5:], axis=1)
    scores = rows[:, 4] * rows[np.arange(len(rows)), classes + 5]
    indices = np.flatnonzero(scores >= candidate_threshold)
    # Stable ordering makes candidate IDs reproducible for equal-score fixtures.
    indices = indices[np.argsort(-scores[indices], kind="stable")]
    boxes = np.empty((len(rows), 4), dtype=np.float64)
    geometry = rows[:, :4].astype(np.float64)
    boxes[:, :2] = geometry[:, :2] - geometry[:, 2:4] / 2
    boxes[:, 2:] = geometry[:, :2] + geometry[:, 2:4] / 2
    if np.any(boxes[:, 2:] <= boxes[:, :2]):
        raise InferenceOutputError("bounding box loses positive area at output precision")
    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    kept: list[int] = []
    while len(indices):
        index = int(indices[0])
        kept.append(index)
        rest = indices[1:]
        overlap = np.maximum(0, np.minimum(boxes[index, 2:], boxes[rest, 2:])
                             - np.maximum(boxes[index, :2], boxes[rest, :2]))
        intersection = overlap[:, 0] * overlap[:, 1]
        iou = intersection / (areas[index] + areas[rest] - intersection)
        indices = rest[(classes[rest] != classes[index]) | (iou <= nms_iou_threshold)]
    candidates: list[DetectionCandidate] = []
    for index in kept:
        try:
            bbox = transform.model_to_image_bbox(tuple(boxes[index]))
        except PreprocessError as error:
            raise InferenceOutputError(str(error)) from error
        candidates.append(DetectionCandidate(
            f"candidate-{len(candidates) + 1}", COLORS[int(classes[index])],
            bbox, float(scores[index]),
        ))
    return candidates


@dataclass
class ScanResult:
    batch_id: str
    scan_id: str
    image_space: str
    model_version: str
    calibration_version: str
    status: str = ScanStatus.OK.value
    detections: tuple[DetectionCandidate, ...] = ()
    original_image_ref: str = ""
    annotated_image_ref: str = ""
    reason: str = ""
    captured_at: str = ""
    timings_ms: dict[str, float] = field(default_factory=dict)


class VisionScanner:
    def __init__(self, camera: Callable[[], Image], inference: Callable[[Tensor], Tensor],
                 image_store: FileImageStore, *, config: "VisionConfig",
                 model_version: str, verified_capture=None) -> None:
        if not model_version.strip():
            raise ValueError("model_version is required")
        self.camera = camera
        self.verified_capture = verified_capture
        self.inference = inference
        self.image_store = image_store
        self.config = config
        self.model_version = model_version
        self._lock = Lock()

    def scan(self, batch_id: str, scan_id: str) -> ScanResult:
        """Caller must confirm the calibrated observing pose before this call."""
        requested_ns = monotonic_ns()
        with self._lock:
            return self._scan(batch_id, scan_id, requested_ns)

    def _scan(self, batch_id: str, scan_id: str, requested_ns: int) -> ScanResult:
        started = perf_counter()
        config = self.config
        result = ScanResult(batch_id, scan_id, config.calibration.image_space,
                            self.model_version, config.calibration.version)
        evidence: dict[str, Any] = {
            "config_sha256": config.sha256, "configuration": config.data,
            "input_contract": "RGB float32 NCHW /255; raw YOLOv5 [1,N,9]",
        }
        try:
            self.image_store.begin(batch_id, scan_id)
        except Exception as error:
            self._fail(result, ScanStatus.IMAGE_SAVE_ERROR, f"scan reservation failed: {error}")
            return result
        stage = ScanStatus.CAPTURE_ERROR
        try:
            capture_start = perf_counter()
            if self.verified_capture is None:
                image = self.camera()
                validate_image(image, config.raw_size)
                result.captured_at = datetime.now(timezone.utc).isoformat()
            else:
                capture_evidence = evidence["capture_evidence"] = {}
                image, result.captured_at = self.verified_capture(
                    batch_id, scan_id, requested_ns, capture_evidence)
            result.timings_ms["capture"] = (perf_counter() - capture_start) * 1000
            stage = ScanStatus.IMAGE_SAVE_ERROR
            save_start = perf_counter()
            result.original_image_ref = self.image_store.save_image(scan_id, "original", image)
            result.timings_ms["original_save"] = (perf_counter() - save_start) * 1000
            stage = ScanStatus.INFERENCE_ERROR
            preprocess_start = perf_counter()
            calibrated = rectify_image(image, config.raw_to_image, config.calibration.image_size)
            prepared = prepare_image(calibrated, config.model_size)
            evidence["letterbox"] = asdict(prepared.transform)
            evidence["input"] = self._tensor_evidence(prepared.data)
            result.timings_ms["preprocess"] = (perf_counter() - preprocess_start) * 1000
            inference_start = perf_counter()
            output = self.inference(prepared.data)
            result.timings_ms["inference"] = (perf_counter() - inference_start) * 1000
            postprocess_start = perf_counter()
            candidates = parse_candidates(output, prepared.transform,
                                          candidate_threshold=config.candidate_threshold,
                                          nms_iou_threshold=config.nms_iou_threshold)
            evidence["output"] = self._tensor_evidence(output)
            annotated = self._annotate(calibrated, candidates)
            result.timings_ms["postprocess"] = (perf_counter() - postprocess_start) * 1000
            stage = ScanStatus.IMAGE_SAVE_ERROR
            save_start = perf_counter()
            result.annotated_image_ref = self.image_store.save_image(scan_id, "annotated", annotated)
            result.timings_ms["annotated_save"] = (perf_counter() - save_start) * 1000
            result.detections = tuple(candidates)
        except Exception as error:
            self._fail(result, stage, f"{stage.value.lower()}: {error}")
        result.timings_ms["processing_total"] = (perf_counter() - started) * 1000
        record_start = perf_counter()
        # Total in the record excludes its own write; the returned timing includes it.
        result.timings_ms["total"] = result.timings_ms["processing_total"]
        try:
            self.image_store.save_record(scan_id, {**asdict(result), **evidence})
        except Exception as error:
            self._fail(result, ScanStatus.IMAGE_SAVE_ERROR, f"metadata save failed: {error}")
        result.timings_ms["metadata_save"] = (perf_counter() - record_start) * 1000
        result.timings_ms["total"] = (perf_counter() - started) * 1000
        return result

    @staticmethod
    def _fail(result: ScanResult, status: ScanStatus, reason: str) -> None:
        result.status = status.value
        result.detections = ()
        result.reason = "; ".join(filter(None, (result.reason, reason)))

    @staticmethod
    def _tensor_evidence(tensor: Tensor) -> dict[str, Any]:
        return {"shape": list(tensor.shape), "dtype": str(tensor.dtype),
                "sha256": sha256(tensor.tobytes()).hexdigest()}

    @staticmethod
    def _annotate(image: Image, candidates: list[DetectionCandidate]) -> Image:
        annotated = image.copy()
        colors = {"red": (0, 0, 255), "green": (0, 255, 0),
                  "blue": (255, 0, 0), "yellow": (0, 255, 255)}
        for candidate in candidates:
            left, top, right, bottom = candidate.bbox_px
            # Clip drawing only; preserve the box so localization can reject
            # an out-of-image target without discarding other candidates.
            left, top = max(0, left), max(0, top)
            right, bottom = min(image.shape[1], right), min(image.shape[0], bottom)
            if right <= left or bottom <= top:
                continue
            color = colors[candidate.color]
            cv2.rectangle(annotated, (left, top), (right - 1, bottom - 1), color, 2)
            cv2.putText(annotated, f"{candidate.detection_id} {candidate.color} {candidate.score:.3f}",
                        (left, max(12, top - 4)), cv2.FONT_HERSHEY_SIMPLEX, .4, color, 1)
        return annotated
