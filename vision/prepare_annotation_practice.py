"""Prepare manual YOLO annotation practice data from confirmed boxes."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np
import yaml

from .image_io import ANNOTATION_COLORS_BGR, ImageReadError, read_image_bgr, write_png

PACKAGE_DIR = Path(__file__).resolve().parent
CONFIG_DIR = PACKAGE_DIR / "config"
DEFAULT_SOURCE_DIR = PACKAGE_DIR / "sample_data" / "course_reference"
CLASSES_CONFIG = CONFIG_DIR / "dataset_classes.yaml"
PRACTICE_CONFIG = CONFIG_DIR / "annotation_practice.json"

SCHEMA_VERSION = 1
PURPOSE = "annotation_practice_only"
BBOX_KIND = "whole_visible_object"
SPLIT = "practice"
SOURCE_KIND = "reference"


class PracticeError(ValueError):
    """Raised for expected input or output problems."""


def load_classes(path: Path = CLASSES_CONFIG) -> list[str]:
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise PracticeError(f"cannot load class config {path.name}: {exc}") from exc
    names = document.get("names") if isinstance(document, dict) else None
    if not isinstance(names, list) or not names:
        raise PracticeError(f"class config {path.name} must define a non-empty names list")
    if any(not isinstance(name, str) or not name.strip() for name in names):
        raise PracticeError(f"class config {path.name} contains an invalid class name")
    if len({name.casefold() for name in names}) != len(names):
        raise PracticeError(f"class config {path.name} contains duplicate class names")
    return list(names)


def load_practice_config(path: Path = PRACTICE_CONFIG) -> dict:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PracticeError(f"cannot load practice config {path.name}: {exc}") from exc
    if not isinstance(document, dict):
        raise PracticeError(f"practice config {path.name} must contain a JSON object")
    if document.get("purpose") != PURPOSE:
        raise PracticeError(f"practice config purpose must be {PURPOSE!r}")
    if document.get("bbox_format") != "xyxy_exclusive":
        raise PracticeError("practice config bbox_format must be 'xyxy_exclusive'")
    if document.get("bbox_kind") != BBOX_KIND:
        raise PracticeError(f"practice config bbox_kind must be {BBOX_KIND!r}")
    group_id = document.get("group_id")
    if not isinstance(group_id, str) or not group_id.strip():
        raise PracticeError("practice config group_id must be a non-empty string")
    if not isinstance(document.get("source"), str):
        raise PracticeError("practice config source must be a string")
    annotations = document.get("annotations")
    if not isinstance(annotations, list) or not annotations:
        raise PracticeError("practice config annotations must be a non-empty list")
    return document


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def prepare_item(annotation: object, index: int, source_dir: Path, classes: list[str]) -> dict:
    if not isinstance(annotation, dict):
        raise PracticeError(f"annotation {index} must be an object")
    image_name = annotation.get("image")
    if not isinstance(image_name, str) or not image_name.strip():
        raise PracticeError(f"annotation {index} image must be a non-empty string")
    image_rel = Path(image_name)
    if image_rel.is_absolute() or image_rel.drive or image_rel.anchor or image_rel.name != image_name:
        raise PracticeError(f"annotation {index} image must be a plain filename: {image_name!r}")
    if image_rel.suffix.lower() != ".png" or not image_rel.stem:
        raise PracticeError(f"annotation {index} image must be a PNG file: {image_name!r}")

    source_path = (source_dir / image_rel).resolve()
    try:
        source_path.relative_to(source_dir.resolve())
    except ValueError as exc:
        raise PracticeError(f"annotation {index} image escapes source directory: {image_name!r}") from exc
    if not source_path.is_file():
        raise PracticeError(f"annotation {index} image is missing: {source_path}")

    color = annotation.get("color")
    if not isinstance(color, str) or color not in classes:
        raise PracticeError(f"annotation {index} color is not in class config: {color!r}")

    bbox = annotation.get("bbox_px")
    if not isinstance(bbox, list) or len(bbox) != 4 or any(not _is_number(value) for value in bbox):
        raise PracticeError(f"annotation {index} bbox_px must contain four numbers")
    if not all(math.isfinite(float(value)) for value in bbox):
        raise PracticeError(f"annotation {index} bbox_px must be finite")
    x_min, y_min, x_max, y_max = (float(value) for value in bbox)
    if not (x_min < x_max and y_min < y_max):
        raise PracticeError(f"annotation {index} bbox_px has zero or negative area")

    try:
        image = read_image_bgr(source_path)
    except (ImageReadError, OSError, ValueError) as exc:
        raise PracticeError(f"annotation {index} image cannot be read: {exc}") from exc
    height, width = image.shape[:2]
    if x_min < 0 or y_min < 0 or x_max > width or y_max > height:
        raise PracticeError(
            f"annotation {index} bbox_px {bbox} is outside image bounds {width}x{height}"
        )

    return {
        "index": index,
        "source_path": source_path,
        "image_name": image_name,
        "stem": image_rel.stem,
        "color": color,
        "bbox_px": list(bbox),
        "image_width": width,
        "image_height": height,
        "image": image,
    }


def normalized_label(class_id: int, bbox: list, width: int, height: int) -> str:
    x_min, y_min, x_max, y_max = (float(value) for value in bbox)
    x_center = (x_min + x_max) / 2.0 / width
    y_center = (y_min + y_max) / 2.0 / height
    box_width = (x_max - x_min) / width
    box_height = (y_max - y_min) / height
    return f"{class_id} {x_center:.10f} {y_center:.10f} {box_width:.10f} {box_height:.10f}\n"


def render_preview(image: np.ndarray, item: dict) -> np.ndarray:
    annotated = image.copy()
    height, width = annotated.shape[:2]
    x_min, y_min, x_max, y_max = (int(round(float(value))) for value in item["bbox_px"])
    right = max(x_min, min(x_max - 1, width - 1))
    bottom = max(y_min, min(y_max - 1, height - 1))
    draw_color = ANNOTATION_COLORS_BGR.get(item["color"], (255, 255, 255))
    cv2.rectangle(annotated, (x_min, y_min), (right, bottom), draw_color, 2)

    text = f"{item['color']} manual"
    text_y = y_min - 6 if y_min >= 18 else min(height - 6, y_min + 18)
    cv2.putText(
        annotated,
        text,
        (x_min, text_y),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        draw_color,
        1,
        cv2.LINE_AA,
    )
    return annotated


def build_contact_sheet(entries: list[dict]) -> np.ndarray:
    columns = 2 if len(entries) > 1 else 1
    rows = math.ceil(len(entries) / columns)
    max_width = 480
    max_height = 340
    caption_height = 28
    padding = 12
    cell_width = max_width + 2 * padding
    cell_height = max_height + caption_height + 2 * padding
    sheet = np.full((rows * cell_height, columns * cell_width, 3), 240, dtype=np.uint8)

    for index, entry in enumerate(entries):
        row, column = divmod(index, columns)
        cell_x = column * cell_width
        cell_y = row * cell_height
        image = entry["preview"]
        height, width = image.shape[:2]
        scale = min(max_width / width, max_height / height, 1.0)
        if scale < 1.0:
            image = cv2.resize(
                image,
                (max(1, int(round(width * scale))), max(1, int(round(height * scale)))),
                interpolation=cv2.INTER_AREA,
            )
        height, width = image.shape[:2]
        image_x = cell_x + padding + (max_width - width) // 2
        image_y = cell_y + padding + (max_height - height) // 2
        sheet[image_y : image_y + height, image_x : image_x + width] = image
        caption = f"{entry['image_name']} | {entry['color']} manual"
        cv2.putText(
            sheet,
            caption,
            (cell_x + padding, cell_y + padding + max_height + 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 0, 0),
            1,
            cv2.LINE_AA,
        )
    return sheet


def output_targets(output_dir: Path, items: list[dict]) -> list[Path]:
    targets = [output_dir / "manifest.json", output_dir / "contact_sheet.png"]
    for item in items:
        targets.append(output_dir / "images" / f"{item['stem']}.png")
        targets.append(output_dir / "labels" / f"{item['stem']}.txt")
        targets.append(output_dir / "previews" / f"{item['stem']}.png")
    return targets


def check_output_conflicts(targets: list[Path]) -> None:
    folded_names = [str(path).casefold() for path in targets]
    if len(folded_names) != len(set(folded_names)):
        raise PracticeError("output file names collide after case normalization")
    conflicts = [str(path) for path in targets if path.exists() or path.is_symlink()]
    if conflicts:
        raise PracticeError("refusing to overwrite existing output(s): " + ", ".join(conflicts))


def generate(source_dir: Path, output_dir: Path) -> list[Path]:
    source_dir = Path(source_dir)
    output_dir = Path(output_dir)
    if not source_dir.is_dir():
        raise PracticeError(f"source directory does not exist: {source_dir}")
    if output_dir.exists() and not output_dir.is_dir():
        raise PracticeError(f"output path is not a directory: {output_dir}")

    classes = load_classes()
    config = load_practice_config()
    items = [
        prepare_item(annotation, index, source_dir, classes)
        for index, annotation in enumerate(config["annotations"])
    ]
    if len({item["stem"].casefold() for item in items}) != len(items):
        raise PracticeError("source image stems collide after case normalization")

    targets = output_targets(output_dir, items)
    check_output_conflicts(targets)

    (output_dir / "images").mkdir(parents=True, exist_ok=True)
    (output_dir / "labels").mkdir(parents=True, exist_ok=True)
    (output_dir / "previews").mkdir(parents=True, exist_ok=True)

    manifest_items: list[dict] = []
    contact_entries: list[dict] = []
    for item in items:
        image_relative = f"images/{item['stem']}.png"
        label_relative = f"labels/{item['stem']}.txt"
        preview_relative = f"previews/{item['stem']}.png"
        class_id = classes.index(item["color"])
        label_text = normalized_label(
            class_id,
            item["bbox_px"],
            item["image_width"],
            item["image_height"],
        )
        preview = render_preview(item["image"], item)

        shutil.copyfile(item["source_path"], output_dir / image_relative)
        (output_dir / label_relative).write_text(label_text, encoding="utf-8", newline="\n")
        write_png(preview, output_dir / preview_relative)

        manifest_items.append(
            {
                "image": image_relative,
                "label": label_relative,
                "group_id": config["group_id"],
                "split": SPLIT,
                "source_kind": SOURCE_KIND,
                "bbox_px": item["bbox_px"],
                "color": item["color"],
            }
        )
        contact_entries.append(
            {
                "preview": preview,
                "image_name": item["image_name"],
                "color": item["color"],
            }
        )

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "purpose": PURPOSE,
        "bbox_kind": BBOX_KIND,
        "classes": classes,
        "source": config["source"],
        "items": manifest_items,
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    write_png(build_contact_sheet(contact_entries), output_dir / "contact_sheet.png")
    return targets


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Create manual YOLO annotation practice data")
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        generate(args.source_dir, args.output_dir)
    except (PracticeError, ImageReadError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"error: unexpected failure: {exc}", file=sys.stderr)
        return 2
    print(f"wrote annotation practice data to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
