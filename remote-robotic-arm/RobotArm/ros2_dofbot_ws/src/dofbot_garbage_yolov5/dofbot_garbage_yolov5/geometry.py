import json
from pathlib import Path

import cv2
import numpy as np


def read_XYT(path):
    values = dict(
        line.strip().split("=", 1)
        for line in Path(path).read_text().splitlines() if "=" in line
    )
    try:
        xy = [int(values["x"]), int(values["y"])]
        threshold = int(values["thresh"])
    except (KeyError, ValueError) as exc:
        raise ValueError(f"Invalid XYT calibration file: {path}") from exc
    if any(not 0 <= angle <= 180 for angle in xy) or not 0 <= threshold <= 255:
        raise ValueError(f"Invalid XYT calibration values: {path}")
    return xy, threshold


def read_dp(path):
    points = np.fromfile(path, dtype=np.int32)
    if points.size != 8:
        raise ValueError(f"Expected four int32 calibration corners in {path}")
    return points.reshape(4, 2)


def Perspective_transform(dp, image):
    points = np.asarray(dp, dtype=np.float32)
    if points.shape != (4, 2) or not np.isfinite(points).all():
        raise ValueError("Expected four finite perspective calibration corners")
    corners = {}
    for x, y in points:
        if not 0 <= x < 640 or not 0 <= y < 480:
            raise ValueError("Calibration corner outside the 640x480 camera image")
        key = ("left" if x < 320 else "right", "upper" if y < 240 else "lower")
        if key in corners:
            raise ValueError("Expected one calibration corner in each image quadrant")
        corners[key] = [x, y]
    source = np.float32([
        corners[("left", "upper")], corners[("left", "lower")],
        corners[("right", "lower")], corners[("right", "upper")],
    ])
    target = np.float32([[0, 0], [0, 480], [640, 480], [640, 0]])
    return cv2.warpPerspective(
        image, cv2.getPerspectiveTransform(source, target), (640, 480)
    )


class TopFaceParallax:
    """Moves a block's top-face position back to the board point beneath it.

    The rectification is exact only on the board plane. Seen from the tilted camera,
    a block top lands farther from the camera's board point by `scale`. The values
    are fitted for one observation view and block height (config/parallax.json).
    """

    def __init__(self, scale, center_m, top_face_px, edge_start_m, edge_gain):
        values = [scale, *center_m, *top_face_px, edge_start_m, edge_gain]
        if len(values) != 7 or not np.isfinite(values).all():
            raise ValueError("Expected finite parallax scale, centre, top-face size and edge terms")
        if scale < 1 or min(top_face_px) <= 0 or edge_start_m <= 0 or edge_gain < 0:
            raise ValueError("Parallax scale must be >= 1; sizes, edge start and gain positive")
        self.scale = float(scale)
        self.center_m = tuple(map(float, center_m))
        self.top_face_px = tuple(map(float, top_face_px))
        self.edge_start_m = float(edge_start_m)
        self.edge_gain = float(edge_gain)

    def top_face_center(self, bbox_px):
        """Top-face pixel centre; a box cut by the image edge is rebuilt from its intact side."""
        u0, v0, u1, v1 = map(float, bbox_px)
        width, height = self.top_face_px
        return _axis_center(u0, u1, 640, 3, width), _axis_center(v0, v1, 480, 10, height)

    def correct(self, x, y):
        cx, cy = self.center_m
        x, y = cx + (x - cx) / self.scale, cy + (y - cy) / self.scale
        # Blocks against the side edges were placed 3.5-3.8 mm too near the centre line:
        # there the top face is displaced less than the fitted scale predicts. Push only
        # targets beyond edge_start_m outward; the fitted interior stays unchanged.
        beyond = abs(x) - self.edge_start_m
        if beyond > 0:
            x += float(np.sign(x)) * self.edge_gain * beyond
        return x, y


def _axis_center(low, high, size, margin, nominal):
    clipped_low, clipped_high = low < margin, high > size - margin
    if clipped_low and clipped_high:
        raise ValueError("Detection is cut by the image edge on both sides")
    if clipped_low:
        return high - nominal / 2
    if clipped_high:
        return low + nominal / 2
    return (low + high) / 2


def read_parallax(path, observe_xy):
    try:
        values = json.loads(Path(path).read_text())
        fitted_xy = [int(angle) for angle in values["observation_xy"]]
        parallax = TopFaceParallax(
            values["scale"], values["center_m"], values["top_face_px"],
            values["edge_start_m"], values["edge_gain"],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid parallax configuration: {path}") from exc
    if fitted_xy != list(observe_xy):
        raise ValueError(
            f"{path} was fitted at observation {fitted_xy}, not {list(observe_xy)}; refit it"
        )
    return parallax


class BoardCoordinates:
    """Rectified board: image left is -x, image bottom is the near edge; metres."""

    def __init__(self, width_m=0.16, depth_m=0.16, near_edge_y_m=0.20,
                 offset_xy=(0.0, 0.0), parallax=None):
        values = [width_m, depth_m, near_edge_y_m, *offset_xy]
        if len(values) != 5 or not np.isfinite(values).all():
            raise ValueError("Expected finite board dimensions and x/y offsets")
        if width_m <= 0 or depth_m <= 0 or near_edge_y_m <= 0:
            raise ValueError("Board dimensions and near-edge distance must be positive")
        self.width_m = float(width_m)
        self.depth_m = float(depth_m)
        self.near_edge_y_m = float(near_edge_y_m)
        self.offset_xy = tuple(map(float, offset_xy))
        self.parallax = parallax

    def pixel_to_base(self, pixel):
        """With parallax set, the pixel is a block top-face position."""
        u, v = map(float, pixel)
        if not _inside_image(u, v):
            raise ValueError("Pixel lies outside the calibrated 640x480 board")
        return self._to_base(u, v)

    def bbox_to_base(self, bbox_px):
        u0, v0, u1, v1 = map(float, bbox_px)
        if not (_inside_image(u0, v0) and _inside_image(u1, v1)):
            raise ValueError("Pixel lies outside the calibrated 640x480 board")
        if self.parallax is None:
            return self._to_base((u0 + u1) / 2, (v0 + v1) / 2)
        # A top face rebuilt from a cut box may centre just outside the image.
        return self._to_base(*self.parallax.top_face_center(bbox_px))

    def _to_base(self, u, v):
        x = (u - 320) * self.width_m / 640
        y = self.near_edge_y_m + (480 - v) * self.depth_m / 480
        if self.parallax is not None:
            x, y = self.parallax.correct(x, y)
        return x + self.offset_xy[0], y + self.offset_xy[1]


def _inside_image(u, v):
    return bool(np.isfinite([u, v]).all()) and 0 <= u <= 640 and 0 <= v <= 480


def read_offsets(path):
    values = [float(value) for value in Path(path).read_text().split()]
    if len(values) != 2 or not np.isfinite(values).all():
        raise ValueError(f"Expected two finite x/y offsets in {path}")
    return values
