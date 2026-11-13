from __future__ import annotations

import copy
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from vision.color_baseline import detect_colors, load_config


def hsv_bgr(hue: int, saturation: int = 255, value: int = 255) -> tuple[int, int, int]:
    bgr = cv2.cvtColor(
        np.uint8([[[hue, saturation, value]]]),
        cv2.COLOR_HSV2BGR,
    )[0, 0]
    return int(bgr[0]), int(bgr[1]), int(bgr[2])


def fill_rect(image: np.ndarray, box: tuple[int, int, int, int], color: tuple[int, int, int]) -> None:
    x_min, y_min, x_max, y_max = box
    image[y_min:y_max, x_min:x_max] = color


def test_detects_known_four_color_boxes_in_expected_order() -> None:
    image = np.zeros((180, 160, 3), dtype=np.uint8)
    expected = [
        ("red", (10, 10, 50, 40), hsv_bgr(0)),
        ("red", (90, 10, 140, 40), hsv_bgr(175)),
        ("yellow", (10, 60, 50, 90), hsv_bgr(30)),
        ("green", (90, 60, 140, 90), hsv_bgr(60)),
        ("blue", (10, 110, 50, 140), hsv_bgr(120)),
    ]
    for _, box, color in expected:
        fill_rect(image, box, color)

    detections = detect_colors(image, load_config())

    assert [item["color"] for item in detections] == [item[0] for item in expected]
    assert [item["bbox_px"] for item in detections] == [list(item[1]) for item in expected]
    assert all(item["method"] == "hsv_contour" for item in detections)
    assert all(item["score_kind"] == "contour_fill_ratio" for item in detections)
    assert all(0.0 < item["score"] <= 1.0 for item in detections)


def test_detects_target_touching_right_and_bottom_edges() -> None:
    image = np.zeros((120, 140, 3), dtype=np.uint8)
    fill_rect(image, (100, 80, 140, 120), hsv_bgr(120))

    detections = detect_colors(image, load_config())

    assert len(detections) == 1
    assert detections[0]["bbox_px"] == [100, 80, 140, 120]


def test_empty_background_returns_empty_list() -> None:
    image = np.zeros((100, 120, 3), dtype=np.uint8)

    assert detect_colors(image, load_config()) == []


def test_contours_below_min_area_are_ignored() -> None:
    image = np.zeros((100, 120, 3), dtype=np.uint8)
    fill_rect(image, (10, 10, 25, 25), hsv_bgr(120))

    assert detect_colors(image, load_config()) == []


def test_rejects_invalid_image_inputs() -> None:
    config = load_config()
    with pytest.raises(ValueError, match="uint8"):
        detect_colors(np.zeros((20, 20, 3), dtype=np.uint16), config)
    with pytest.raises(ValueError, match="shape"):
        detect_colors(np.zeros((20, 20), dtype=np.uint8), config)
    with pytest.raises(ValueError, match="non-empty"):
        detect_colors(np.zeros((0, 0, 3), dtype=np.uint8), config)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda config: config["morphology"].update(kernel_size=2), "positive odd"),
        (lambda config: config["morphology"].update(kernel_size=0), "positive odd"),
        (lambda config: config.update(min_area_px=0), "positive number"),
        (lambda config: config.update(min_area_px=float("nan")), "finite"),
        (lambda config: config.update(min_area_px=float("inf")), "finite"),
        (lambda config: config.update(min_area_px=float("-inf")), "finite"),
        (lambda config: config["colors"].pop("blue"), "exactly"),
        (lambda config: config["colors"]["red"]["ranges"][0].update(lower=(180, 90, 60)), "Hue"),
    ],
)
def test_rejects_invalid_config(mutate, message: str) -> None:
    config = copy.deepcopy(load_config())
    mutate(config)

    with pytest.raises(ValueError, match=message):
        detect_colors(np.zeros((30, 30, 3), dtype=np.uint8), config)
