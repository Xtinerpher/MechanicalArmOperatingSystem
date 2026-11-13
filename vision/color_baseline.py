"""Pure in-memory HSV color detection."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "config" / "color_baseline.yaml"
EXPECTED_COLORS = ("red", "yellow", "green", "blue")


def load_config(path: Path | None = None) -> dict:
    """Load and validate the color baseline configuration."""

    config_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    try:
        with config_path.open("r", encoding="utf-8") as config_file:
            raw_config = yaml.safe_load(config_file)
    except OSError as exc:
        raise ValueError(f"cannot read config {config_path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML config {config_path}: {exc}") from exc

    return _validate_config(raw_config)


def detect_colors(image_bgr: np.ndarray, config: dict) -> list[dict]:
    """Detect colored top regions in an in-memory uint8 BGR image."""

    _validate_image(image_bgr)
    validated = _validate_config(config)

    hsv_image = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
    kernel_size = validated["morphology"]["kernel_size"]
    kernel = np.ones((kernel_size, kernel_size), dtype=np.uint8)
    min_area = validated["min_area_px"]

    detections: list[dict] = []
    for color, color_config in validated["colors"].items():
        ranges = color_config["ranges"]
        mask = np.zeros(hsv_image.shape[:2], dtype=np.uint8)
        for interval in ranges:
            lower = interval["lower"]
            upper = interval["upper"]
            color_mask = cv2.inRange(
                hsv_image,
                np.asarray(lower, dtype=np.uint8),
                np.asarray(upper, dtype=np.uint8),
            )
            mask = cv2.bitwise_or(mask, color_mask)

        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for contour in contours:
            area = float(cv2.contourArea(contour))
            if area < min_area:
                continue

            x, y, width, height = cv2.boundingRect(contour)
            if width <= 0 or height <= 0:
                continue

            fill_ratio = area / float(width * height)
            fill_ratio = min(1.0, max(0.0, fill_ratio))
            detections.append(
                {
                    "color": color,
                    "bbox_px": [int(x), int(y), int(x + width), int(y + height)],
                    "method": "hsv_contour",
                    "score": fill_ratio,
                    "score_kind": "contour_fill_ratio",
                }
            )

    detections.sort(key=lambda item: (item["bbox_px"][1], item["bbox_px"][0], item["color"]))
    return detections


def _validate_image(image_bgr: np.ndarray) -> None:
    if not isinstance(image_bgr, np.ndarray):
        raise ValueError("image_bgr must be a numpy.ndarray")
    if image_bgr.dtype != np.uint8:
        raise ValueError(f"image_bgr must have dtype uint8, got {image_bgr.dtype}")
    if image_bgr.ndim != 3 or image_bgr.shape[2] != 3:
        raise ValueError(f"image_bgr must have shape (H, W, 3), got {image_bgr.shape}")
    if image_bgr.shape[0] <= 0 or image_bgr.shape[1] <= 0:
        raise ValueError("image_bgr must be non-empty")


def _validate_config(raw_config: Any) -> dict:
    if not isinstance(raw_config, dict):
        raise ValueError("config must be a mapping")

    unknown_keys = set(raw_config) - {"colors", "min_area_px", "morphology"}
    if unknown_keys:
        raise ValueError(f"unknown config keys: {sorted(unknown_keys)}")

    colors = raw_config.get("colors")
    if not isinstance(colors, dict):
        raise ValueError("config.colors must be a mapping")
    if set(colors) != set(EXPECTED_COLORS):
        raise ValueError(f"config.colors must contain exactly {EXPECTED_COLORS}")

    normalized_colors: dict[str, dict[str, list[dict[str, tuple[int, int, int]]]]] = {}
    for color in EXPECTED_COLORS:
        color_config = colors[color]
        if not isinstance(color_config, dict):
            raise ValueError(f"config.colors.{color} must be a mapping")
        ranges = color_config.get("ranges")
        if not isinstance(ranges, list) or not ranges:
            raise ValueError(f"config.colors.{color}.ranges must be a non-empty list")

        normalized_ranges: list[dict[str, tuple[int, int, int]]] = []
        for index, interval in enumerate(ranges):
            if not isinstance(interval, dict):
                raise ValueError(f"config.colors.{color}.ranges[{index}] must be a mapping")
            lower = _validate_hsv_triplet(interval.get("lower"), f"colors.{color}.ranges[{index}].lower")
            upper = _validate_hsv_triplet(interval.get("upper"), f"colors.{color}.ranges[{index}].upper")
            if any(low > high for low, high in zip(lower, upper)):
                raise ValueError(f"config.colors.{color}.ranges[{index}] lower must not exceed upper")
            normalized_ranges.append({"lower": lower, "upper": upper})
        normalized_colors[color] = {"ranges": normalized_ranges}

    min_area = raw_config.get("min_area_px")
    if isinstance(min_area, bool) or not isinstance(min_area, (int, float)):
        raise ValueError("config.min_area_px must be a positive number")
    if not math.isfinite(min_area):
        raise ValueError("config.min_area_px must be finite")
    if min_area <= 0:
        raise ValueError("config.min_area_px must be a positive number")

    morphology = raw_config.get("morphology", {})
    if not isinstance(morphology, dict):
        raise ValueError("config.morphology must be a mapping")
    kernel_size = morphology.get("kernel_size", 3)
    if isinstance(kernel_size, bool) or not isinstance(kernel_size, int):
        raise ValueError("config.morphology.kernel_size must be an integer")
    if kernel_size <= 0 or kernel_size % 2 == 0:
        raise ValueError("config.morphology.kernel_size must be a positive odd integer")

    return {
        "colors": normalized_colors,
        "min_area_px": min_area,
        "morphology": {"kernel_size": kernel_size},
    }


def _validate_hsv_triplet(value: Any, name: str) -> tuple[int, int, int]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"config.{name} must contain exactly three integers")
    if any(isinstance(channel, bool) or not isinstance(channel, int) for channel in value):
        raise ValueError(f"config.{name} must contain integers")

    hue, saturation, brightness = value
    if not 0 <= hue <= 179:
        raise ValueError(f"config.{name}[0] Hue must be in [0, 179]")
    if not 0 <= saturation <= 255:
        raise ValueError(f"config.{name}[1] Saturation must be in [0, 255]")
    if not 0 <= brightness <= 255:
        raise ValueError(f"config.{name}[2] Value must be in [0, 255]")
    return hue, saturation, brightness
