"""Command-line entry point for offline color inference."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .color_baseline import detect_colors, load_config
from .image_io import ImageReadError, annotate_detections, read_image_bgr, write_png

SCHEMA_VERSION = "offline-color-v1"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp"}


class CliError(ValueError):
    """Raised for expected command-line failures."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m vision", description="Offline HSV color baseline")
    subparsers = parser.add_subparsers(dest="command", required=True)
    infer_parser = subparsers.add_parser("infer", help="run inference on one image or a flat image directory")
    infer_parser.add_argument("--input", required=True, type=Path, help="single image or flat directory")
    infer_parser.add_argument("--output-dir", required=True, type=Path, help="directory for new outputs")
    infer_parser.add_argument("--config", type=Path, default=None, help="optional YAML config path")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "infer":
            return run_inference(args.input, args.output_dir, args.config)
    except (CliError, ImageReadError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"error: unexpected failure: {exc}", file=sys.stderr)
        return 2
    return 2


def run_inference(input_path: Path, output_dir: Path, config_path: Path | None) -> int:
    images = collect_images(input_path)
    config = load_config(config_path)
    output_dir = Path(output_dir)

    if output_dir.exists() and not output_dir.is_dir():
        raise CliError(f"output path is not a directory: {output_dir}")

    target_paths = [output_dir / "summary.json"]
    for source_path in images:
        target_paths.extend(per_image_targets(output_dir, source_path.name))
    check_output_conflicts(target_paths)

    output_dir.mkdir(parents=True, exist_ok=True)

    records: list[dict] = []
    failure_count = 0
    for source_path in images:
        try:
            record = process_image(source_path, output_dir, config)
        except Exception as exc:
            failure_count += 1
            error_message = f"{type(exc).__name__}: {exc}"
            records.append(
                {
                    "source": source_path.name,
                    "status": "error",
                    "detection_count": None,
                    "json_path": None,
                    "annotated_path": None,
                    "error": error_message,
                }
            )
            print(f"error: {source_path.name}: {exc}", file=sys.stderr)
        else:
            records.append(record)

    success_count = len(images) - failure_count
    summary = {
        "schema_version": SCHEMA_VERSION,
        "total": len(images),
        "success_count": success_count,
        "failure_count": failure_count,
        "images": records,
    }
    try:
        write_json(output_dir / "summary.json", summary)
    except OSError as exc:
        raise CliError(f"cannot write summary.json: {exc}") from exc

    print(f"processed {len(images)} image(s): {success_count} succeeded, {failure_count} failed")
    return 0 if failure_count == 0 else 2


def collect_images(input_path: Path) -> list[Path]:
    input_path = Path(input_path)
    if not input_path.exists():
        raise CliError(f"input path does not exist: {input_path}")
    if input_path.is_file():
        if not is_supported_image(input_path):
            raise CliError(f"input file is not a supported image: {input_path.name}")
        return [input_path]
    if not input_path.is_dir():
        raise CliError(f"input path is neither a file nor a directory: {input_path}")

    images = [path for path in input_path.iterdir() if path.is_file() and is_supported_image(path)]
    images.sort(key=lambda path: (path.name.casefold(), path.name))
    if not images:
        raise CliError(f"no supported images found in input directory: {input_path}")
    return images


def is_supported_image(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_SUFFIXES


def per_image_targets(output_dir: Path, source_name: str) -> tuple[Path, Path]:
    return output_dir / f"{source_name}.json", output_dir / f"{source_name}_annotated.png"


def check_output_conflicts(target_paths: list[Path]) -> None:
    folded_names = [path.name.casefold() for path in target_paths]
    if len(folded_names) != len(set(folded_names)):
        raise CliError("output file names collide after case normalization")

    conflicts = [path.name for path in target_paths if path.exists() or path.is_symlink()]
    if conflicts:
        joined = ", ".join(sorted(conflicts))
        raise CliError(f"output target(s) already exist; refusing to overwrite: {joined}")


def process_image(source_path: Path, output_dir: Path, config: dict) -> dict:
    image = read_image_bgr(source_path)
    detections = detect_colors(image, config)
    document = {
        "schema_version": SCHEMA_VERSION,
        "scan_id": source_path.name,
        "source": source_path.name,
        "image_width": int(image.shape[1]),
        "image_height": int(image.shape[0]),
        "coordinate_frame": "input_image",
        "bbox_format": "xyxy_exclusive",
        "bbox_kind": "colored_region",
        "status": "ok" if detections else "no_target",
        "detections": detections,
    }

    json_path, annotated_path = per_image_targets(output_dir, source_path.name)
    annotated = annotate_detections(image, detections)
    write_png(annotated, annotated_path)
    write_json(json_path, document)

    return {
        "source": source_path.name,
        "status": document["status"],
        "detection_count": len(detections),
        "json_path": json_path.name,
        "annotated_path": annotated_path.name,
        "error": None,
    }


def write_json(path: Path, document: dict) -> None:
    try:
        path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    except OSError as exc:
        raise OSError(f"cannot write {path.name}: {exc}") from exc


if __name__ == "__main__":
    raise SystemExit(main())
