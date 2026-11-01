from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from vision.check_dataset import check_dataset, main
from vision.image_io import write_png

CLASSES = ["red", "green", "blue", "yellow"]


@pytest.fixture
def tmp_path() -> Path:
    base = PROJECT_ROOT / "vision" / "runs" / "validation" / "pytest_tmp_dataset"
    path = base / f"case-{uuid.uuid4().hex}"
    path.mkdir(parents=True)
    return path


def make_manifest(mode: str, items: list[dict]) -> dict:
    return {
        "schema_version": 1,
        "purpose": "formal" if mode == "formal" else "annotation_practice_only",
        "bbox_kind": "whole_visible_object",
        "classes": list(CLASSES),
        "source": "unit test",
        "items": items,
    }


def write_manifest(root: Path, document: dict) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / "manifest.json"
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def add_image(root: Path, relative: str, value: int) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    write_png(np.full((48, 64, 3), value, dtype=np.uint8), path)
    return path


def add_label(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def make_item(
    mode: str,
    index: int = 0,
    group_id: str | None = None,
    split: str | None = None,
    image: str | None = None,
    label: str | None = None,
) -> dict:
    item = {
        "image": image or f"images/img_{index}.png",
        "label": label or f"labels/img_{index}.txt",
        "group_id": group_id or f"group_{index}",
        "split": split or ("train" if mode == "formal" else "practice"),
        "source_kind": "real_capture" if mode == "formal" else "reference",
    }
    if mode == "practice":
        item["color"] = CLASSES[index % len(CLASSES)]
        item["bbox_px"] = [8, 8, 40, 40]
    return item


def write_valid_dataset(
    root: Path,
    mode: str,
    label_text: str = "0 0.5000000000 0.5000000000 0.2500000000 0.2500000000\n",
) -> Path:
    add_image(root, "images/img_0.png", 20)
    add_label(root, "labels/img_0.txt", label_text)
    return write_manifest(root, make_manifest(mode, [make_item(mode)]))


def error_text(report: dict) -> str:
    return "\n".join(item["reason"] for item in report["errors"])


def test_valid_formal_and_practice_collections(tmp_path: Path) -> None:
    for mode in ("formal", "practice"):
        root = tmp_path / mode
        items = [make_item(mode, 0), make_item(mode, 1)]
        add_image(root, "images/img_0.png", 20)
        add_image(root, "images/img_1.png", 40)
        add_label(root, "labels/img_0.txt", "0 0.5 0.5 0.2 0.2\n")
        add_label(root, "labels/img_1.txt", "2 0.3 0.4 0.1 0.2\n")
        manifest = write_manifest(root, make_manifest(mode, items))

        report = check_dataset(manifest, mode)

        assert report["valid"], report["errors"]
        assert report["counts"]["images"] == 2
        assert report["counts"]["instances_by_class"] == {
            "red": 1,
            "green": 0,
            "blue": 1,
            "yellow": 0,
        }
        expected_split = "train" if mode == "formal" else "practice"
        assert report["counts"]["images_by_split"] == {expected_split: 2}


def test_formal_mode_rejects_practice_manifest(tmp_path: Path) -> None:
    manifest = write_valid_dataset(tmp_path / "practice", "practice")

    report = check_dataset(manifest, "formal")

    assert not report["valid"]
    reasons = error_text(report)
    assert "purpose" in reasons
    assert "source_kind" in reasons
    assert "split" in reasons


def test_empty_labels_are_valid_without_conflicting_metadata(tmp_path: Path) -> None:
    formal_manifest = write_valid_dataset(tmp_path / "formal", "formal", "")
    formal_report = check_dataset(formal_manifest, "formal")
    assert formal_report["valid"], formal_report["errors"]
    assert formal_report["counts"]["images"] == 1
    assert sum(formal_report["counts"]["instances_by_class"].values()) == 0

    practice_root = tmp_path / "practice"
    practice_item = make_item("practice")
    practice_item.pop("bbox_px")
    add_image(practice_root, "images/img_0.png", 20)
    add_label(practice_root, "labels/img_0.txt", "")
    practice_manifest = write_manifest(
        practice_root,
        make_manifest("practice", [practice_item]),
    )
    practice_report = check_dataset(practice_manifest, "practice")
    assert practice_report["valid"], practice_report["errors"]


def test_practice_empty_label_conflicts_with_bbox_metadata(tmp_path: Path) -> None:
    manifest = write_valid_dataset(tmp_path / "practice", "practice", "")

    report = check_dataset(manifest, "practice")

    assert not report["valid"]
    assert "empty label conflicts" in error_text(report)


def test_missing_label_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "missing_label"
    add_image(root, "images/img_0.png", 20)
    manifest = write_manifest(root, make_manifest("formal", [make_item("formal")]))

    report = check_dataset(manifest, "formal")

    assert not report["valid"]
    assert "label file is missing" in error_text(report)


def test_bad_image_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "bad_image"
    image_path = root / "images" / "img_0.png"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"not a png")
    add_label(root, "labels/img_0.txt", "0 0.5 0.5 0.2 0.2\n")
    manifest = write_manifest(root, make_manifest("formal", [make_item("formal")]))

    report = check_dataset(manifest, "formal")

    assert not report["valid"]
    assert "image cannot be read" in error_text(report)


@pytest.mark.parametrize(
    ("label_text", "expected"),
    [
        ("0 0.5 0.5 0.2\n", "5 columns"),
        ("0 nan 0.5 0.2 0.2\n", "finite"),
        ("0 inf 0.5 0.2 0.2\n", "finite"),
        ("4 0.5 0.5 0.2 0.2\n", "out of range"),
        ("0.5 0.5 0.5 0.2 0.2\n", "integer"),
        ("0 0.5 0.5 0.0 0.2\n", "positive"),
        ("0 0.95 0.5 0.2 0.2\n", "edges"),
        ("0 0.5 0.5 0.2 -0.1\n", "within [0, 1]"),
    ],
)
def test_bad_label_lines_are_rejected(
    tmp_path: Path,
    label_text: str,
    expected: str,
) -> None:
    manifest = write_valid_dataset(tmp_path, "formal", label_text)

    report = check_dataset(manifest, "formal")

    assert not report["valid"]
    assert expected in error_text(report)


def test_invalid_coordinate_line_is_not_counted(tmp_path: Path) -> None:
    label_text = "0 0.5 0.5 0.2 0.2\n1 0.95 0.5 0.2 0.2\n"
    manifest = write_valid_dataset(tmp_path, "formal", label_text)

    report = check_dataset(manifest, "formal")

    assert not report["valid"]
    assert "box edges" in error_text(report)
    assert report["counts"]["instances_by_class"] == {
        "red": 1,
        "green": 0,
        "blue": 0,
        "yellow": 0,
    }


def test_duplicate_image_and_label_paths_are_rejected(tmp_path: Path) -> None:
    root = tmp_path / "duplicate_paths"
    add_image(root, "images/img_0.png", 20)
    add_label(root, "labels/img_0.txt", "0 0.5 0.5 0.2 0.2\n")
    add_label(root, "labels/img_1.txt", "1 0.5 0.5 0.2 0.2\n")
    items = [
        make_item("formal", 0),
        make_item("formal", 1, image="images/img_0.png", label="labels/img_1.txt"),
        make_item("formal", 2, image="images/img_2.png", label="labels/img_0.txt"),
    ]
    add_image(root, "images/img_2.png", 80)
    manifest = write_manifest(root, make_manifest("formal", items))

    report = check_dataset(manifest, "formal")

    reasons = error_text(report)
    assert "duplicate image path" in reasons
    assert "duplicate label path" in reasons


def test_duplicate_image_sha256_is_rejected_even_within_one_split(tmp_path: Path) -> None:
    root = tmp_path / "duplicate_hash"
    add_image(root, "images/img_0.png", 20)
    add_image(root, "images/img_1.png", 20)
    add_label(root, "labels/img_0.txt", "0 0.5 0.5 0.2 0.2\n")
    add_label(root, "labels/img_1.txt", "1 0.5 0.5 0.2 0.2\n")
    manifest = write_manifest(
        root,
        make_manifest("formal", [make_item("formal", 0), make_item("formal", 1)]),
    )

    report = check_dataset(manifest, "formal")

    assert not report["valid"]
    assert "duplicate image content" in error_text(report)


def test_same_group_across_splits_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "group_split"
    add_image(root, "images/img_0.png", 20)
    add_image(root, "images/img_1.png", 40)
    add_label(root, "labels/img_0.txt", "0 0.5 0.5 0.2 0.2\n")
    add_label(root, "labels/img_1.txt", "1 0.5 0.5 0.2 0.2\n")
    items = [
        make_item("formal", 0, group_id="shared", split="train"),
        make_item("formal", 1, group_id="shared", split="val"),
    ]
    manifest = write_manifest(root, make_manifest("formal", items))

    report = check_dataset(manifest, "formal")

    assert not report["valid"]
    assert "appears across splits" in error_text(report)


def test_paths_must_be_relative_and_inside_manifest_directory(tmp_path: Path) -> None:
    root = tmp_path / "case"
    outside = tmp_path / "outside.png"
    write_png(np.full((48, 64, 3), 10, dtype=np.uint8), outside)
    add_label(root, "labels/img_0.txt", "0 0.5 0.5 0.2 0.2\n")
    outside_item = make_item("formal", image="../outside.png")
    absolute_item = make_item("formal", 1, image=str(outside.resolve()))
    absolute_item["label"] = "labels/img_0.txt"
    manifest = write_manifest(root, make_manifest("formal", [outside_item, absolute_item]))

    report = check_dataset(manifest, "formal")

    reasons = error_text(report)
    assert "inside the manifest directory" in reasons
    assert "path must be relative" in reasons


def test_cli_defaults_to_formal_and_returns_two_for_practice(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest = write_valid_dataset(tmp_path / "practice", "practice")

    exit_code = main(["--manifest", str(manifest)])

    assert exit_code == 2
    output = capsys.readouterr().out
    report = json.loads(output)
    assert report["valid"] is False
    assert report["errors"]


def test_corrupt_manifest_is_reported_without_traceback(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{not valid json", encoding="utf-8")

    report = check_dataset(manifest, "formal")

    assert report["valid"] is False
    assert "invalid JSON" in error_text(report)
    assert main(["--manifest", str(manifest), "--mode", "formal"]) == 2
    assert json.loads(capsys.readouterr().out)["valid"] is False
