from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import cv2
import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]

RED = (0, 0, 255)
YELLOW = (0, 255, 255)
GREEN = (0, 255, 0)
BLUE = (255, 0, 0)


@pytest.fixture
def work_dir() -> Path:
    base = PROJECT_ROOT / "vision" / "runs" / "validation" / "pytest_tmp"
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"case-{uuid.uuid4().hex}"
    path.mkdir()
    return path


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(PROJECT_ROOT) + os.pathsep + environment.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "vision", "infer", *args],
        cwd=PROJECT_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def run_generate(*args: str) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(PROJECT_ROOT) + os.pathsep + environment.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "vision.generate_samples", *args],
        cwd=PROJECT_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def write_image(path: Path, image: np.ndarray, extension: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    selected_extension = extension or path.suffix
    success, encoded = cv2.imencode(selected_extension, image)
    assert success
    encoded.tofile(str(path))


def read_image(path: Path) -> np.ndarray:
    encoded = np.fromfile(str(path), dtype=np.uint8)
    image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    assert image is not None
    return image


def blank_image(width: int = 220, height: int = 160) -> np.ndarray:
    return np.zeros((height, width, 3), dtype=np.uint8)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_single_image_chinese_paths_and_output_schema(work_dir: Path) -> None:
    input_dir = work_dir / "输入图片"
    output_dir = work_dir / "输出结果"
    image = blank_image()
    image[20:70, 30:100] = BLUE
    source = input_dir / "积木场景.png"
    write_image(source, image)

    result = run_cli("--input", str(source), "--output-dir", str(output_dir))

    assert result.returncode == 0, result.stderr
    document = read_json(output_dir / "积木场景.png.json")
    assert document["schema_version"] == "offline-color-v1"
    assert document["scan_id"] == "积木场景.png"
    assert document["source"] == "积木场景.png"
    assert document["image_width"] == 220
    assert document["image_height"] == 160
    assert document["coordinate_frame"] == "input_image"
    assert document["bbox_format"] == "xyxy_exclusive"
    assert document["bbox_kind"] == "colored_region"
    assert document["status"] == "ok"
    assert document["detections"][0]["bbox_px"] == [30, 20, 100, 70]
    annotated = read_image(output_dir / "积木场景.png_annotated.png")
    assert annotated.shape == image.shape


def test_batch_distinguishes_same_stem_extensions_and_writes_summary(work_dir: Path) -> None:
    input_dir = work_dir / "batch"
    output_dir = work_dir / "batch_out"
    png_image = blank_image()
    png_image[10:60, 10:60] = RED
    jpg_image = blank_image()
    jpg_image[70:120, 120:190] = BLUE
    empty_image = blank_image()
    write_image(input_dir / "same.png", png_image)
    write_image(input_dir / "same.jpg", jpg_image)
    write_image(input_dir / "empty.bmp", empty_image)
    (input_dir / "manifest.json").write_text("{not an image}", encoding="utf-8")

    result = run_cli("--input", str(input_dir), "--output-dir", str(output_dir))

    assert result.returncode == 0, result.stderr
    assert read_json(output_dir / "same.png.json")["detections"][0]["color"] == "red"
    assert read_json(output_dir / "same.jpg.json")["detections"][0]["color"] == "blue"
    empty_document = read_json(output_dir / "empty.bmp.json")
    assert empty_document["status"] == "no_target"
    assert empty_document["detections"] == []
    assert read_image(output_dir / "empty.bmp_annotated.png").shape == empty_image.shape

    summary = read_json(output_dir / "summary.json")
    assert summary["total"] == 3
    assert summary["success_count"] == 3
    assert summary["failure_count"] == 0
    assert {record["source"]: record["detection_count"] for record in summary["images"]} == {
        "empty.bmp": 0,
        "same.jpg": 1,
        "same.png": 1,
    }


def test_directory_with_corrupt_image_processes_others_and_exits_two(work_dir: Path) -> None:
    input_dir = work_dir / "mixed"
    output_dir = work_dir / "mixed_out"
    image = blank_image()
    image[20:80, 20:90] = GREEN
    write_image(input_dir / "good.png", image)
    (input_dir / "broken.png").write_bytes(b"not a real image")

    result = run_cli("--input", str(input_dir), "--output-dir", str(output_dir))

    assert result.returncode == 2
    assert "broken.png" in result.stderr
    assert (output_dir / "good.png.json").exists()
    assert not (output_dir / "broken.png.json").exists()
    summary = read_json(output_dir / "summary.json")
    assert summary["success_count"] == 1
    assert summary["failure_count"] == 1
    broken_record = next(item for item in summary["images"] if item["source"] == "broken.png")
    assert broken_record["status"] == "error"
    assert broken_record["detection_count"] is None
    assert broken_record["error"]


def test_empty_image_file_reports_clear_error(work_dir: Path) -> None:
    source = work_dir / "empty_file.png"
    source.write_bytes(b"")
    output_dir = work_dir / "empty_file_out"

    result = run_cli("--input", str(source), "--output-dir", str(output_dir))

    assert result.returncode == 2
    assert "file is empty" in result.stderr
    assert "cannot decode image empty_file.png" in result.stderr
    assert not (output_dir / "empty_file.png.json").exists()
    summary = read_json(output_dir / "summary.json")
    assert summary["failure_count"] == 1
    assert summary["images"][0]["status"] == "error"


def test_invalid_config_exits_two_without_creating_output(work_dir: Path) -> None:
    source = work_dir / "scene.png"
    write_image(source, blank_image())
    config = work_dir / "bad.yaml"
    config.write_text("min_area_px: 300\ncolors: {}\n", encoding="utf-8")
    output_dir = work_dir / "bad_config_out"

    result = run_cli("--input", str(source), "--output-dir", str(output_dir), "--config", str(config))

    assert result.returncode == 2
    assert "error:" in result.stderr.lower()
    assert not output_dir.exists()


def test_existing_output_conflict_does_not_modify_any_target(work_dir: Path) -> None:
    input_dir = work_dir / "conflict"
    output_dir = work_dir / "conflict_out"
    write_image(input_dir / "a.png", blank_image())
    write_image(input_dir / "b.png", blank_image())
    output_dir.mkdir()
    existing = output_dir / "a.png_annotated.png"
    original_bytes = b"sentinel-output"
    existing.write_bytes(original_bytes)

    result = run_cli("--input", str(input_dir), "--output-dir", str(output_dir))

    assert result.returncode == 2
    assert "refusing to overwrite" in result.stderr
    assert existing.read_bytes() == original_bytes
    assert not (output_dir / "a.png.json").exists()
    assert not (output_dir / "b.png.json").exists()
    assert not (output_dir / "b.png_annotated.png").exists()
    assert not (output_dir / "summary.json").exists()


def test_missing_or_empty_input_exits_two(work_dir: Path) -> None:
    empty_dir = work_dir / "empty_input"
    empty_dir.mkdir()
    result = run_cli("--input", str(empty_dir), "--output-dir", str(work_dir / "empty_out"))
    assert result.returncode == 2
    assert "no supported images" in result.stderr

    missing_result = run_cli(
        "--input", str(work_dir / "missing.png"), "--output-dir", str(work_dir / "missing_out")
    )
    assert missing_result.returncode == 2
    assert "does not exist" in missing_result.stderr


def test_generated_samples_match_expected_and_cli_output(work_dir: Path) -> None:
    sample_dir = work_dir / "synthetic"
    output_dir = work_dir / "synthetic_out"

    generated = run_generate("--output-dir", str(sample_dir))
    assert generated.returncode == 0, generated.stderr
    expected_document = read_json(sample_dir / "expected.json")
    assert expected_document["bbox_format"] == "xyxy_exclusive"
    assert expected_document["bbox_kind"] == "colored_region"
    assert set(expected_document["images"]) == {
        "four_colors.png",
        "empty.png",
        "edge_blue.png",
        "red_hue_wrap.png",
        "two_green.png",
    }

    inferred = run_cli("--input", str(sample_dir), "--output-dir", str(output_dir))
    assert inferred.returncode == 0, inferred.stderr
    for filename, expected_detections in expected_document["images"].items():
        document = read_json(output_dir / f"{filename}.json")
        actual_detections = [
            {"color": item["color"], "bbox_px": item["bbox_px"]} for item in document["detections"]
        ]
        assert actual_detections == expected_detections
        annotated = read_image(output_dir / f"{filename}_annotated.png")
        assert annotated.shape[1] == document["image_width"]
        assert annotated.shape[0] == document["image_height"]

    summary = read_json(output_dir / "summary.json")
    assert summary["total"] == 5
    assert summary["success_count"] == 5
    assert summary["failure_count"] == 0
    assert read_json(output_dir / "empty.png.json")["status"] == "no_target"

    original_expected = (sample_dir / "expected.json").read_bytes()
    conflict = run_generate("--output-dir", str(sample_dir))
    assert conflict.returncode == 2
    assert "refusing to overwrite" in conflict.stderr
    assert (sample_dir / "expected.json").read_bytes() == original_expected
