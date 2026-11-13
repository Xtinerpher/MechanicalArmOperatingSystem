"""Image and annotation helpers with Windows Unicode path support."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

ANNOTATION_COLORS_BGR = {
    "red": (0, 0, 255),
    "yellow": (0, 255, 255),
    "green": (0, 255, 0),
    "blue": (255, 0, 0),
}


class ImageReadError(ValueError):
    """Raised when an image cannot be decoded."""


def read_image_bgr(path: Path) -> np.ndarray:
    """Read a BGR image through numpy so Unicode paths work on Windows."""

    try:
        encoded = np.fromfile(str(path), dtype=np.uint8)
    except OSError as exc:
        raise ImageReadError(f"cannot read image {path.name}: {exc}") from exc

    if encoded.size == 0:
        raise ImageReadError(f"cannot decode image {path.name}: file is empty")

    try:
        image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    except cv2.error as exc:
        raise ImageReadError(f"cannot decode image {path.name}: {exc}") from exc
    if image is None or image.size == 0:
        raise ImageReadError(f"cannot decode image {path.name}")
    return image


def encode_png(image_bgr: np.ndarray) -> np.ndarray:
    """Encode an image to PNG bytes in memory."""

    success, encoded = cv2.imencode(".png", image_bgr)
    if not success:
        raise OSError("failed to encode PNG")
    return encoded


def write_png(image_bgr: np.ndarray, path: Path) -> None:
    """Write a PNG through numpy for Unicode path support."""

    encoded = encode_png(image_bgr)
    try:
        encoded.tofile(str(path))
    except OSError as exc:
        raise OSError(f"cannot write image {path.name}: {exc}") from exc


def annotate_detections(image_bgr: np.ndarray, detections: list[dict]) -> np.ndarray:
    """Draw detections on a copy of the original image."""

    annotated = image_bgr.copy()
    height, width = annotated.shape[:2]
    for detection in detections:
        x_min, y_min, x_max, y_max = detection["bbox_px"]
        color = detection["color"]
        draw_color = ANNOTATION_COLORS_BGR.get(color, (255, 255, 255))
        right = max(int(x_min), min(int(x_max) - 1, width - 1))
        bottom = max(int(y_min), min(int(y_max) - 1, height - 1))
        cv2.rectangle(annotated, (int(x_min), int(y_min)), (right, bottom), draw_color, 2)

        label = f"{color} {detection['score']:.3f}"
        label_y = int(y_min) - 6 if int(y_min) >= 18 else min(height - 5, int(y_min) + 18)
        cv2.putText(
            annotated,
            label,
            (max(0, int(x_min)), label_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            draw_color,
            1,
            cv2.LINE_AA,
        )
    return annotated
