"""Copy local course images into a numbered, source-separated workspace."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

PROJECT_ROOT = Path(__file__).resolve().parents[2]
GROUPS = (
    ("platform_original", "course_supplied_candidate", "platform_original_unknown_scene"),
    ("supplement", "course_supplied_candidate", "platform_supplement_unknown_scene"),
    ("course_reference", "reference_only", "course_reference_montage"),
    ("external_reference", "reference_only", "external_official_tutorial"),
)


def natural_key(value: str) -> list:
    return [int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", value)]


def collect_sources(materials_root: Path) -> list[tuple[str, str, bytes]]:
    sources = []
    archive = materials_root / "积木原始图片.zip"
    with zipfile.ZipFile(archive) as package:
        names = sorted(
            (name for name in package.namelist() if Path(name).suffix.lower() in {".jpg", ".jpeg", ".png"}),
            key=natural_key,
        )
        sources.extend(("platform_original", f"{archive.name}!/{name}", package.read(name)) for name in names)
    folders = {
        "supplement": materials_root / "另外一些积木图片",
        "course_reference": PROJECT_ROOT / "vision" / "sample_data" / "course_reference",
        "external_reference": PROJECT_ROOT / "vision" / "sample_data" / "external_reference",
    }
    for category, folder in folders.items():
        for path in sorted(folder.iterdir(), key=lambda p: natural_key(p.name)):
            if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png"}:
                sources.append((category, f"{folder.name}/{path.name}", path.read_bytes()))
    return sources


def create_workspace(materials_root: Path, output_dir: Path) -> dict:
    if output_dir.exists():
        raise ValueError(f"Refusing to overwrite existing directory: {output_dir}")
    sources = collect_sources(materials_root)
    entries, seen, payloads = [], {}, []
    definitions = {name: (purpose, group_id) for name, purpose, group_id in GROUPS}
    for category, source, data in sources:
        digest = hashlib.sha256(data).hexdigest()
        if digest in seen:
            seen[digest]["aliases"].append(source)
            continue
        with Image.open(io.BytesIO(data)) as picture:
            picture.load()
            width, height = picture.size
            image_format = picture.format
        suffix = ".jpg" if image_format == "JPEG" else ".png" if image_format == "PNG" else None
        if suffix is None:
            raise ValueError(f"Unsupported source format: {source}: {image_format}")
        identifier = len(entries) + 1
        stem = f"{identifier:06d}"
        purpose, group_id = definitions[category]
        item = {
            "id": identifier,
            "image": f"{category}/images/{stem}{suffix}",
            "annotation": f"{category}/annotations/{stem}.json",
            "label": f"{category}/labels/{stem}.txt",
            "source": source,
            "aliases": [],
            "sha256": digest,
            "width": width,
            "height": height,
            "category": category,
            "purpose": purpose,
            "group_id": group_id,
            "split": "unassigned",
            "annotation_status": "unannotated",
        }
        entries.append(item)
        seen[digest] = item
        payloads.append((item, data))

    output_dir.mkdir(parents=True)
    for name, _, _ in GROUPS:
        for directory in ("images", "annotations", "labels"):
            (output_dir / name / directory).mkdir(parents=True)
    for item, data in payloads:
        (output_dir / item["image"]).write_bytes(data)
    document = {
        "schema_version": 1,
        "purpose": "annotation_workspace_not_a_training_split",
        "note": "课程原图和补充图待人工标注及场景复核；参考图不进入正式训练或验收。编号不表示类别。",
        "items": entries,
    }
    (output_dir / "source_index.json").write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (output_dir / "编号来源对照.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        columns = ["id", "image", "source", "sha256", "width", "height", "group_id", "purpose", "split", "annotation_status"]
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(entries)
    for category, _, _ in GROUPS:
        candidates = [item for item in entries if item["category"] == category]
        # A visual index is for review; it is never used as training input.
        columns, cell_width, cell_height = 6, 192, 166
        rows = (len(candidates) + columns - 1) // columns
        if not rows:
            continue
        sheet = Image.new("RGB", (columns * cell_width, rows * cell_height), "white")
        draw = ImageDraw.Draw(sheet)
        for position, item in enumerate(candidates):
            with Image.open(output_dir / item["image"]) as picture:
                thumb = ImageOps.contain(picture.convert("RGB"), (180, 138))
            x, y = (position % columns) * cell_width, (position // columns) * cell_height
            sheet.paste(thumb, (x + (cell_width - thumb.width) // 2, y + 4))
            draw.text((x + 6, y + 145), Path(item["image"]).name, fill="black")
        sheet.save(output_dir / category / "contact_sheet.jpg", quality=90)
    return {
        "images": len(entries),
        "counts": {name: sum(item["category"] == name for item in entries) for name, _, _ in GROUPS},
        "source_duplicates": len(sources) - len(entries),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materials-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(create_workspace(args.materials_root, args.output_dir), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
