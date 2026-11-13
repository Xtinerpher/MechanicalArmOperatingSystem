"""Export reviewed Labelme rectangles to YOLO detection labels."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from PIL import Image
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def convert_annotation(document: dict, width: int, height: int, names: list[str]) -> str:
    if not isinstance(document, dict):
        raise ValueError("Annotation root must be an object")
    if document.get("imageWidth") != width or document.get("imageHeight") != height:
        raise ValueError("Annotation dimensions do not match the source image")
    shapes = document.get("shapes")
    if not isinstance(shapes, list):
        raise ValueError("Missing shapes list; an explicit empty list is required for reviewed background")
    lines = []
    for index, shape in enumerate(shapes):
        if not isinstance(shape, dict) or shape.get("shape_type") != "rectangle":
            raise ValueError(f"Shape {index}: use rectangle annotations")
        color = shape.get("label")
        if color not in names:
            raise ValueError(f"Shape {index}: unknown class {color!r}")
        points = shape.get("points")
        if not isinstance(points, list) or len(points) != 2:
            raise ValueError(f"Shape {index}: a rectangle requires two corner points")
        if any(not isinstance(point, list) or len(point) != 2 for point in points):
            raise ValueError(f"Shape {index}: invalid corner points")
        values = [value for point in points for value in point]
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in values):
            raise ValueError(f"Shape {index}: coordinates must be finite numbers")
        x1, x2 = sorted((float(points[0][0]), float(points[1][0])))
        y1, y2 = sorted((float(points[0][1]), float(points[1][1])))
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise ValueError(f"Shape {index}: rectangle is empty or outside the image")
        normalized = ((x1 + x2) / (2 * width), (y1 + y2) / (2 * height), (x2 - x1) / width, (y2 - y1) / height)
        lines.append(f"{names.index(color)} " + " ".join(f"{value:.10f}" for value in normalized))
    return "\n".join(lines) + ("\n" if lines else "")


def export_annotations(images: Path, annotations: Path, output: Path) -> dict:
    names = yaml.safe_load((PROJECT_ROOT / "vision/config/dataset_classes.yaml").read_text(encoding="utf-8"))["names"]
    if not images.is_dir() or not annotations.is_dir():
        raise ValueError("Image and annotation directories must exist")
    pictures = sorted(path for path in images.iterdir() if path.suffix.lower() in {".jpg", ".jpeg", ".png"})
    by_stem = {path.stem: path for path in pictures}
    if len(by_stem) != len(pictures):
        raise ValueError("Image stems must be unique")
    plans = []
    for annotation in sorted(annotations.glob("*.json")):
        image_path = by_stem.get(annotation.stem)
        if image_path is None:
            raise ValueError(f"{annotation.name}: no matching image")
        document = json.loads(annotation.read_text(encoding="utf-8"))
        if not isinstance(document, dict):
            raise ValueError(f"{annotation.name}: annotation root must be an object")
        declared_name = str(document.get("imagePath", "")).replace("\\", "/").rsplit("/", 1)[-1]
        if declared_name != image_path.name:
            raise ValueError(f"{annotation.name}: imagePath does not match its image")
        with Image.open(image_path) as image:
            image.load()
            text = convert_annotation(document, *image.size, names)
        destination = output / f"{image_path.stem}.txt"
        if destination.exists():
            raise ValueError(f"Refusing to overwrite {destination}; export to a new directory")
        plans.append((destination, text))
    if not plans:
        raise ValueError("No reviewed JSON annotations found; unannotated images are not background")
    output.mkdir(parents=True, exist_ok=True)
    for destination, text in plans:
        with destination.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    return {"labels_exported": len(plans), "unannotated_images": len(pictures) - len(plans), "instances": sum(len(text.splitlines()) for _, text in plans)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = export_annotations(args.images, args.annotations, args.output)
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps({"valid": True, **report}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
