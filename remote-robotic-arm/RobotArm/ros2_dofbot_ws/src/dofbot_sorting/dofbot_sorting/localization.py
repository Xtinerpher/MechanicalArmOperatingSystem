"""Checked planar pixel-to-base localization; no motion or device imports."""

from dataclasses import dataclass
import math
from typing import Iterable, TYPE_CHECKING

if TYPE_CHECKING:
    from dofbot_garbage_yolov5.geometry import BoardCoordinates

from .contracts import PointMm
from .preprocess import checked_homography, PreprocessError, validate_size


class LocalizationError(ValueError):
    """One candidate cannot safely produce a grab point."""


class CalibrationError(LocalizationError):
    """A global calibration problem must block the batch, not skip a target."""


@dataclass(frozen=True)
class Calibration:
    image_space: str
    image_size: tuple[int, int]
    version: str
    homography: tuple[tuple[float, float, float], ...] | None
    workspace_mm: tuple[float, float, float, float]
    z_mm: float
    unit_scale_to_mm: float = 1.0
    board: "BoardCoordinates | None" = None

    def __post_init__(self) -> None:
        if not self.image_space.strip() or not self.version.strip():
            raise CalibrationError("image space and calibration version are required")
        try:
            validate_size(self.image_size)
            if self.board is None:
                checked_homography(self.homography)
            elif self.homography is not None or self.image_size != (640, 480):
                raise CalibrationError("Task 17 uses a 640x480 rectified board without another transform")
        except (PreprocessError, TypeError, ValueError) as error:
            raise CalibrationError(str(error)) from error
        if (len(self.workspace_mm) != 4
                or not all(math.isfinite(v) for v in self.workspace_mm)):
            raise CalibrationError("workspace_mm needs four finite bounds")
        xmin, xmax, ymin, ymax = self.workspace_mm
        if xmin >= xmax or ymin >= ymax:
            raise CalibrationError("workspace bounds must have positive extent")
        if (not math.isfinite(self.z_mm) or not math.isfinite(self.unit_scale_to_mm)
                or self.unit_scale_to_mm <= 0):
            raise CalibrationError("height must be finite and unit scale positive")


class Localizer:
    def __init__(self, calibration: Calibration) -> None:
        self.calibration = calibration

    def localize(self, bbox_px: Iterable[float], image_space: str) -> PointMm:
        calibration = self.calibration
        if image_space != calibration.image_space:
            raise CalibrationError("image space does not match calibration")
        try:
            left, top, right, bottom = (float(value) for value in bbox_px)
        except (TypeError, ValueError):
            raise LocalizationError("bounding box needs four finite values") from None
        if not all(math.isfinite(v) for v in (left, top, right, bottom)):
            raise LocalizationError("bounding box needs four finite values")
        width, height = calibration.image_size
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise LocalizationError("bounding box is outside the calibration image")
        if calibration.board is not None:
            try:
                x_m, y_m = calibration.board.bbox_to_base((left, top, right, bottom))
            except ValueError as error:
                raise LocalizationError(str(error)) from error
            base_x, base_y = x_m * calibration.unit_scale_to_mm, y_m * calibration.unit_scale_to_mm
        else:
            x, y = (left + right) / 2, (top + bottom) / 2
            (a, b, c), (d, e, f), (g, h, i) = checked_homography(calibration.homography)
            denominator = g * x + h * y + i
            if not math.isfinite(denominator) or abs(denominator) < 1e-12:
                raise LocalizationError("point is on the homography horizon")
            base_x = (a * x + b * y + c) / denominator * calibration.unit_scale_to_mm
            base_y = (d * x + e * y + f) / denominator * calibration.unit_scale_to_mm
        if not all(math.isfinite(v) for v in (base_x, base_y)):
            raise LocalizationError("localization produced a non-finite point")
        xmin, xmax, ymin, ymax = calibration.workspace_mm
        if not (xmin <= base_x <= xmax and ymin <= base_y <= ymax):
            raise LocalizationError("point is outside the calibrated workspace")
        return PointMm(float(base_x), float(base_y), float(calibration.z_mm))
