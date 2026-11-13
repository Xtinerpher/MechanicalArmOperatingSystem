"""Explicit raw → calibrated → letterboxed RGB tensor geometry."""

from dataclasses import dataclass
import math
from typing import Any, cast

import cv2
import numpy as np
from numpy.typing import NDArray

Image = NDArray[np.uint8]
Tensor = NDArray[np.float32]


class PreprocessError(ValueError):
    """Image geometry or pixels cannot be transformed safely."""


def validate_image(image: Image, size: tuple[int, int]) -> None:
    if (not isinstance(image, np.ndarray) or image.dtype != np.uint8
            or image.shape != (size[1], size[0], 3)):
        raise PreprocessError(f"expected BGR uint8 image of size {size}")


def validate_size(size: tuple[int, int]) -> None:
    if len(size) != 2 or any(type(v) is not int or v <= 0 for v in size):
        raise PreprocessError("image sizes must be positive integers")


def checked_homography(matrix: Any) -> NDArray[np.float64]:
    matrix = np.asarray(matrix, dtype=np.float64)
    if matrix.shape != (3, 3) or not np.isfinite(matrix).all():
        raise PreprocessError("homography must be a finite 3x3 matrix")
    # Homographies are invariant under multiplication by a nonzero scalar.
    magnitude = float(np.max(np.abs(matrix)))
    if magnitude == 0 or np.linalg.matrix_rank(matrix / magnitude) != 3:
        raise PreprocessError("homography is singular")
    return matrix / magnitude


def rectify_image(image: Image, raw_to_image: Any, size: tuple[int, int]) -> Image:
    validate_size(size)
    checked_homography(raw_to_image)
    # Preserve the source matrix bytes: rescaling changes interpolation rounding.
    return cast(Image, cv2.warpPerspective(image, np.asarray(raw_to_image, dtype=np.float64), size,
                                         flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT))


@dataclass(frozen=True)
class LetterboxTransform:
    source_width: int
    source_height: int
    model_width: int
    model_height: int
    resized_width: int
    resized_height: int
    pad_x: int
    pad_y: int

    @classmethod
    def from_sizes(cls, source_width: int, source_height: int,
                   model_width: int, model_height: int) -> "LetterboxTransform":
        validate_size((source_width, source_height))
        validate_size((model_width, model_height))
        scale = min(model_width / source_width, model_height / source_height)
        width = max(1, round(source_width * scale))
        height = max(1, round(source_height * scale))
        return cls(source_width, source_height, model_width, model_height,
                   width, height, (model_width - width) // 2, (model_height - height) // 2)

    def source_to_model_point(self, x: float, y: float) -> tuple[float, float]:
        self._finite((x, y))
        return (x * self.resized_width / self.source_width + self.pad_x,
                y * self.resized_height / self.source_height + self.pad_y)

    def model_to_source_point(self, x: float, y: float) -> tuple[float, float]:
        self._finite((x, y))
        return ((x - self.pad_x) * self.source_width / self.resized_width,
                (y - self.pad_y) * self.source_height / self.resized_height)

    def model_to_image_bbox(self, bbox: tuple[float, float, float, float]
                            ) -> tuple[int, int, int, int]:
        if len(bbox) != 4:
            raise PreprocessError("a bounding box needs four coordinates")
        left, top = self.model_to_source_point(bbox[0], bbox[1])
        right, bottom = self.model_to_source_point(bbox[2], bbox[3])
        if right <= left or bottom <= top:
            raise PreprocessError("bounding box must have positive area")
        # Preserve out-of-image boxes for per-target localization rejection.
        # Clipping here would shift the center and hide a truncated object.
        result = (round(left), round(top), round(right), round(bottom))
        if any(not -(2**63) <= value < 2**63 for value in result):
            raise PreprocessError("bounding box cannot be represented by ROS int64")
        if result[2] <= result[0] or result[3] <= result[1]:
            raise PreprocessError("bounding box rounds to zero area")
        return result

    @staticmethod
    def _finite(values: tuple[float, ...]) -> None:
        if not all(math.isfinite(value) for value in values):
            raise PreprocessError("image coordinates must be finite")


@dataclass(frozen=True)
class PreparedFrame:
    data: Tensor
    transform: LetterboxTransform


def prepare_image(image: Image, model_size: tuple[int, int]) -> PreparedFrame:
    """BGR uint8 → bilinear resize, 114 padding, RGB float32 NCHW / 255.

    Record the actual integer resize and asymmetric padding; using the ideal
    scale for inverse boxes introduces errors on odd image dimensions.
    """
    if not isinstance(image, np.ndarray) or image.ndim != 3:
        raise PreprocessError("expected a BGR image")
    height, width = image.shape[:2]
    validate_image(image, (width, height))
    transform = LetterboxTransform.from_sizes(width, height, *model_size)
    resized = cv2.resize(image, (transform.resized_width, transform.resized_height),
                         interpolation=cv2.INTER_LINEAR)
    padded = np.full((model_size[1], model_size[0], 3), 114, dtype=np.uint8)
    x, y = transform.pad_x, transform.pad_y
    padded[y:y + transform.resized_height, x:x + transform.resized_width] = resized
    tensor = np.ascontiguousarray(padded[:, :, ::-1].transpose(2, 0, 1)[None],
                                  dtype=np.float32) / np.float32(255)
    return PreparedFrame(tensor, transform)
