from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from vision.scripts.export_labelme_yolo import convert_annotation, export_annotations

NAMES = ["red", "green", "blue", "yellow"]


def document(shapes: list) -> dict:
    return {"imageWidth": 100, "imageHeight": 80, "imagePath": "../images/000001.png", "shapes": shapes}


def rectangle(label: str = "red", points: list | None = None) -> dict:
    return {"label": label, "shape_type": "rectangle", "points": points if points is not None else [[10, 20], [50, 60]]}


def test_rectangle_and_reviewed_background() -> None:
    assert convert_annotation(document([rectangle()]), 100, 80, NAMES) == "0 0.3000000000 0.5000000000 0.4000000000 0.5000000000\n"
    assert convert_annotation(document([]), 100, 80, NAMES) == ""
    assert convert_annotation(document([rectangle(points=[[50, 60], [10, 20]])]), 100, 80, NAMES).startswith("0 0.300")


@pytest.mark.parametrize("shape", [rectangle("purple"), rectangle(points=[[-1, 20], [50, 60]]), rectangle(points=[[10, 20], [10, 60]]), rectangle(points=[[float("nan"), 20], [50, 60]]), {"label": "red", "shape_type": "polygon", "points": [[0, 0], [1, 1], [3, 3]]}])
def test_bad_shapes_are_rejected(shape: dict) -> None:
    with pytest.raises(ValueError):
        convert_annotation(document([shape]), 100, 80, NAMES)


def test_export_keeps_missing_annotation_unlabeled_and_refuses_overwrite(tmp_path: Path) -> None:
    images, annotations, labels = (tmp_path / name for name in ("images", "annotations", "labels"))
    images.mkdir()
    annotations.mkdir()
    Image.new("RGB", (100, 80)).save(images / "000001.png")
    Image.new("RGB", (100, 80)).save(images / "000002.png")
    (annotations / "000001.json").write_text(json.dumps(document([rectangle()])), encoding="utf-8")
    assert export_annotations(images, annotations, labels) == {"labels_exported": 1, "unannotated_images": 1, "instances": 1}
    assert not (labels / "000002.txt").exists()
    with pytest.raises(ValueError, match="overwrite"):
        export_annotations(images, annotations, labels)
