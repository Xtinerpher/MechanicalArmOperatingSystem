"""Read-only checks for YOLO dataset manifests."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

import yaml

from .image_io import ImageReadError, read_image_bgr

PACKAGE_DIR = Path(__file__).resolve().parent
CLASSES_CONFIG = PACKAGE_DIR / "config" / "dataset_classes.yaml"

SCHEMA_VERSION = 1
BBOX_KIND = "whole_visible_object"
CLASS_ID_PATTERN = re.compile(r"[0-9]+")
TOLERANCE = 1e-8

MODE_RULES = {
    "formal": {
        "purpose": "formal",
        "splits": {"train", "val", "test"},
        "source_kind": "real_capture",
    },
    "practice": {
        "purpose": "annotation_practice_only",
        "splits": {"practice"},
        "source_kind": "reference",
    },
}


def load_class_names(path: Path = CLASSES_CONFIG) -> list[str]:
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"cannot load class config {path.name}: {exc}") from exc
    names = document.get("names") if isinstance(document, dict) else None
    if not isinstance(names, list) or not names:
        raise ValueError(f"class config {path.name} must define a non-empty names list")
    if any(not isinstance(name, str) or not name.strip() for name in names):
        raise ValueError(f"class config {path.name} contains an invalid class name")
    if len({name.casefold() for name in names}) != len(names):
        raise ValueError(f"class config {path.name} contains duplicate class names")
    return list(names)


def add_error(errors: list[dict], file: str, reason: str) -> None:
    errors.append({"file": file, "reason": reason})


def is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def resolve_member(manifest_dir: Path, raw: str) -> Path:
    relative = Path(raw)
    if relative.is_absolute() or relative.drive or relative.anchor:
        raise ValueError("path must be relative")
    resolved = (manifest_dir / relative).resolve()
    try:
        resolved.relative_to(manifest_dir)
    except ValueError as exc:
        raise ValueError("path must stay inside the manifest directory") from exc
    return resolved


def check_bbox_metadata(value: object) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 4
        and all(is_number(item) and math.isfinite(float(item)) for item in value)
    )


def check_label_text(
    text: str,
    label_file: str,
    classes: list[str],
    instance_counts: dict[str, int],
    errors: list[dict],
) -> int:
    non_empty_lines = [
        (line_number, line.strip())
        for line_number, line in enumerate(text.splitlines(), start=1)
        if line.strip()
    ]
    for line_number, line in non_empty_lines:
        location = f"{label_file} line {line_number}"
        fields = line.split()
        if len(fields) != 5:
            add_error(errors, label_file, f"line {line_number}: expected exactly 5 columns")
            continue

        class_token = fields[0]
        class_id: int | None = None
        if CLASS_ID_PATTERN.fullmatch(class_token) is None:
            add_error(errors, label_file, f"line {line_number}: class id must be an integer")
        else:
            class_id = int(class_token)
            if class_id >= len(classes):
                add_error(
                    errors,
                    label_file,
                    f"line {line_number}: class id {class_id} is out of range",
                )
                class_id = None

        try:
            values = [float(field) for field in fields[1:]]
        except ValueError:
            add_error(errors, label_file, f"line {line_number}: coordinates must be numbers")
            continue
        if not all(math.isfinite(value) for value in values):
            add_error(errors, label_file, f"line {line_number}: coordinates must be finite")
            continue
        if any(value < 0.0 or value > 1.0 for value in values):
            add_error(errors, location, "normalized values must be within [0, 1]")
            continue

        x_center, y_center, box_width, box_height = values
        if box_width <= 0.0 or box_height <= 0.0:
            add_error(errors, location, "width and height must be positive")
            continue
        left = x_center - box_width / 2.0
        right = x_center + box_width / 2.0
        top = y_center - box_height / 2.0
        bottom = y_center + box_height / 2.0
        if (
            left < -TOLERANCE
            or top < -TOLERANCE
            or right > 1.0 + TOLERANCE
            or bottom > 1.0 + TOLERANCE
        ):
            add_error(errors, location, "box edges must stay within [0, 1]")
            continue
        if class_id is not None:
            instance_counts[classes[class_id]] += 1
    return len(non_empty_lines)


def run_check(manifest_path: Path, mode: str, report: dict) -> None:
    errors = report["errors"]
    manifest_name = manifest_path.name or str(manifest_path)
    if mode not in MODE_RULES:
        add_error(errors, manifest_name, f"unsupported mode: {mode!r}")
        return

    try:
        expected_classes = load_class_names()
    except ValueError as exc:
        add_error(errors, CLASSES_CONFIG.name, str(exc))
        return
    instance_counts = report["counts"]["instances_by_class"]
    instance_counts.update({name: 0 for name in expected_classes})

    try:
        raw_text = manifest_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        add_error(errors, manifest_name, f"cannot read manifest: {exc}")
        return
    try:
        document = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        add_error(errors, manifest_name, f"invalid JSON: {exc}")
        return
    if not isinstance(document, dict):
        add_error(errors, manifest_name, "manifest root must be a JSON object")
        return

    schema_version = document.get("schema_version")
    if type(schema_version) is not int or schema_version != SCHEMA_VERSION:
        add_error(errors, manifest_name, f"schema_version must be {SCHEMA_VERSION}")
    if document.get("bbox_kind") != BBOX_KIND:
        add_error(errors, manifest_name, f"bbox_kind must be {BBOX_KIND!r}")
    if not isinstance(document.get("source"), str):
        add_error(errors, manifest_name, "source must be a string")

    rules = MODE_RULES[mode]
    if document.get("purpose") != rules["purpose"]:
        add_error(
            errors,
            manifest_name,
            f"mode {mode} requires purpose {rules['purpose']!r}",
        )

    classes = document.get("classes")
    if not isinstance(classes, list) or classes != expected_classes:
        add_error(errors, manifest_name, "classes must exactly match dataset_classes.yaml names")

    items = document.get("items")
    if not isinstance(items, list) or not items:
        add_error(errors, manifest_name, "items must be a non-empty list")
        return
    report["counts"]["images"] = len(items)

    manifest_dir = manifest_path.resolve().parent
    seen_images: dict[str, str] = {}
    seen_labels: dict[str, str] = {}
    seen_hashes: dict[str, str] = {}
    groups: dict[str, set[str]] = {}

    for index, item in enumerate(items):
        item_file = f"{manifest_name} item {index}"
        if not isinstance(item, dict):
            add_error(errors, item_file, "item must be an object")
            continue

        image_value = item.get("image")
        label_value = item.get("label")
        group_id = item.get("group_id")
        split = item.get("split")
        source_kind = item.get("source_kind")

        if not isinstance(group_id, str) or not group_id.strip():
            add_error(errors, item_file, "group_id must be a non-empty string")
        if not isinstance(split, str):
            add_error(errors, item_file, "split must be a string")
        else:
            report["counts"]["images_by_split"][split] = (
                report["counts"]["images_by_split"].get(split, 0) + 1
            )
            if split not in rules["splits"]:
                add_error(
                    errors,
                    item_file,
                    f"split {split!r} is not allowed in {mode} mode",
                )
        if not isinstance(source_kind, str):
            add_error(errors, item_file, "source_kind must be a string")
        elif source_kind != rules["source_kind"]:
            add_error(
                errors,
                item_file,
                f"source_kind must be {rules['source_kind']!r} in {mode} mode",
            )
        if isinstance(group_id, str) and isinstance(split, str):
            groups.setdefault(group_id, set()).add(split)

        color = item.get("color")
        if mode == "practice":
            if not isinstance(color, str) or color not in expected_classes:
                add_error(errors, item_file, "practice color must be a configured class name")
        elif "color" in item and (not isinstance(color, str) or color not in expected_classes):
            add_error(errors, item_file, "color must be a configured class name")

        bbox_present = "bbox_px" in item and bool(item.get("bbox_px"))
        if "bbox_px" in item and not check_bbox_metadata(item.get("bbox_px")):
            add_error(errors, item_file, "bbox_px must contain four finite numbers")

        if not isinstance(image_value, str) or not image_value.strip():
            add_error(errors, item_file, "image must be a non-empty string")
        else:
            image_file = image_value
            try:
                image_path = resolve_member(manifest_dir, image_value)
            except ValueError as exc:
                add_error(errors, image_file, str(exc))
            else:
                image_key = os.path.normcase(str(image_path))
                if image_key in seen_images:
                    add_error(errors, image_file, "duplicate image path")
                else:
                    seen_images[image_key] = image_value
                    if not image_path.is_file():
                        add_error(errors, image_file, "image file is missing")
                    else:
                        try:
                            read_image_bgr(image_path)
                        except (ImageReadError, OSError, ValueError) as exc:
                            add_error(errors, image_file, f"image cannot be read: {exc}")
                        else:
                            try:
                                digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
                            except OSError as exc:
                                add_error(errors, image_file, f"image cannot be hashed: {exc}")
                            else:
                                if digest in seen_hashes:
                                    add_error(
                                        errors,
                                        image_file,
                                        "duplicate image content (SHA256 matches "
                                        f"{seen_hashes[digest]})",
                                    )
                                else:
                                    seen_hashes[digest] = image_value

        if not isinstance(label_value, str) or not label_value.strip():
            add_error(errors, item_file, "label must be a non-empty string")
            continue
        label_file = label_value
        try:
            label_path = resolve_member(manifest_dir, label_value)
        except ValueError as exc:
            add_error(errors, label_file, str(exc))
            continue
        label_key = os.path.normcase(str(label_path))
        if label_key in seen_labels:
            add_error(errors, label_file, "duplicate label path")
            continue
        seen_labels[label_key] = label_value
        if not label_path.is_file():
            add_error(errors, label_file, "label file is missing")
            continue
        try:
            label_text = label_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            add_error(errors, label_file, f"label cannot be read: {exc}")
            continue
        instance_count = check_label_text(
            label_text,
            label_file,
            expected_classes,
            instance_counts,
            errors,
        )
        if mode == "practice" and instance_count == 0 and bbox_present:
            add_error(
                errors,
                label_file,
                "empty label conflicts with non-empty bbox_px metadata",
            )

    for group_id, splits in groups.items():
        if len(splits) > 1:
            add_error(
                errors,
                manifest_name,
                f"group_id {group_id!r} appears across splits: {', '.join(sorted(splits))}",
            )


def check_dataset(manifest_path: Path, mode: str = "formal") -> dict:
    path = Path(manifest_path)
    report = {
        "valid": False,
        "errors": [],
        "counts": {
            "images": 0,
            "instances_by_class": {},
            "images_by_split": {},
        },
    }
    try:
        run_check(path, mode, report)
    except Exception as exc:
        add_error(
            report["errors"],
            path.name or str(path),
            f"unexpected check failure: {exc}",
        )
    report["valid"] = not report["errors"]
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate a read-only YOLO dataset manifest")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--mode", choices=["practice", "formal"], default="formal")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = check_dataset(args.manifest, args.mode)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if report["valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
