"""Generate deterministic synthetic images with known color boxes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from .image_io import write_png

SAMPLE_NAMES = (
    "four_colors.png",
    "empty.png",
    "edge_blue.png",
    "red_hue_wrap.png",
    "two_green.png",
)
EXPECTED_NAME = "expected.json"


def _hsv_bgr(hue: int) -> tuple[int, int, int]:
    bgr = cv2.cvtColor(np.uint8([[[hue, 255, 255]]]), cv2.COLOR_HSV2BGR)[0, 0]
    return int(bgr[0]), int(bgr[1]), int(bgr[2])


def _canvas(width: int, height: int) -> np.ndarray:
    return np.full((height, width, 3), 255, dtype=np.uint8)


def _fill(image: np.ndarray, box: tuple[int, int, int, int], color: tuple[int, int, int]) -> None:
    x_min, y_min, x_max, y_max = box
    image[y_min:y_max, x_min:x_max] = color


def build_samples() -> dict[str, tuple[np.ndarray, list[dict]]]:
    """Build images and their known colored-region boxes."""

    four_colors = _canvas(220, 180)
    four_expected = [
        {"color": "red", "bbox_px": [20, 20, 80, 60]},
        {"color": "yellow", "bbox_px": [120, 20, 180, 60]},
        {"color": "green", "bbox_px": [20, 90, 80, 130]},
        {"color": "blue", "bbox_px": [120, 90, 180, 130]},
    ]
    for expected, hue in zip(four_expected, (0, 30, 60, 120)):
        _fill(four_colors, tuple(expected["bbox_px"]), _hsv_bgr(hue))

    edge_blue = _canvas(140, 120)
    _fill(edge_blue, (100, 80, 140, 120), _hsv_bgr(120))

    red_hue_wrap = _canvas(200, 120)
    _fill(red_hue_wrap, (20, 20, 80, 70), _hsv_bgr(0))
    _fill(red_hue_wrap, (120, 20, 180, 70), _hsv_bgr(175))

    two_green = _canvas(200, 120)
    _fill(two_green, (20, 20, 70, 70), _hsv_bgr(60))
    _fill(two_green, (120, 20, 170, 70), _hsv_bgr(60))

    return {
        "four_colors.png": (four_colors, four_expected),
        "empty.png": (_canvas(160, 120), []),
        "edge_blue.png": (edge_blue, [{"color": "blue", "bbox_px": [100, 80, 140, 120]}]),
        "red_hue_wrap.png": (
            red_hue_wrap,
            [
                {"color": "red", "bbox_px": [20, 20, 80, 70]},
                {"color": "red", "bbox_px": [120, 20, 180, 70]},
            ],
        ),
        "two_green.png": (
            two_green,
            [
                {"color": "green", "bbox_px": [20, 20, 70, 70]},
                {"color": "green", "bbox_px": [120, 20, 170, 70]},
            ],
        ),
    }


def generate_samples(output_dir: Path) -> int:
    """Write all synthetic images and expected.json without overwriting."""

    output_dir = Path(output_dir)
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError(f"output path is not a directory: {output_dir}")

    targets = [output_dir / name for name in (*SAMPLE_NAMES, EXPECTED_NAME)]
    conflicts = [path.name for path in targets if path.exists() or path.is_symlink()]
    if conflicts:
        joined = ", ".join(sorted(conflicts))
        raise ValueError(f"output target(s) already exist; refusing to overwrite: {joined}")

    samples = build_samples()
    expected_document = {
        "schema_version": "synthetic-color-v1",
        "bbox_format": "xyxy_exclusive",
        "bbox_kind": "colored_region",
        "images": {name: expected for name, (_, expected) in samples.items()},
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    for name, (image, _) in samples.items():
        write_png(image, output_dir / name)
    (output_dir / EXPECTED_NAME).write_text(
        json.dumps(expected_document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return len(samples)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m vision.generate_samples")
    parser.add_argument("--output-dir", required=True, type=Path, help="new directory for synthetic samples")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        count = generate_samples(args.output_dir)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"generated {count} synthetic image(s) and expected.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
