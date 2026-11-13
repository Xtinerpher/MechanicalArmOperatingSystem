"""Scan-specific PNG resources. IDs are reserved once, never overwritten."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

import cv2
import numpy as np

from .preprocess import Image


def validate_id(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value):
        raise ValueError("IDs must be 1–128 ASCII letters/digits/_.- starting with a letter/digit")


@dataclass(frozen=True)
class ImageResource:
    scan_id: str
    kind: str
    media_type: str
    image_bytes: bytes


class FileImageStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def begin(self, batch_id: str, scan_id: str) -> None:
        validate_id(batch_id)
        validate_id(scan_id)
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / scan_id).mkdir()  # Atomic reservation, including after restart.

    def save_image(self, scan_id: str, kind: str, image: Image) -> str:
        path = self._path(scan_id, kind)
        ok, encoded = cv2.imencode(".png", image)
        if not ok:
            raise OSError("PNG encoding failed")
        with path.open("xb") as stream:
            stream.write(encoded.tobytes())
        return path.relative_to(self.root).as_posix()

    def save_record(self, scan_id: str, record: dict[str, Any]) -> None:
        validate_id(scan_id)
        with (self.root / scan_id / "scan.json").open("x", encoding="utf-8") as stream:
            json.dump(record, stream, ensure_ascii=False, indent=2, allow_nan=False)

    def read(self, scan_id: str, kind: str) -> ImageResource:
        path = self._path(scan_id, kind)
        try:
            content = path.read_bytes()
        except FileNotFoundError as error:
            raise FileNotFoundError(f"image missing: scan_id={scan_id}, kind={kind}") from error
        try:
            decoded = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR) if content else None
        except cv2.error as error:
            raise OSError(f"image corrupt: scan_id={scan_id}, kind={kind}") from error
        if decoded is None:
            raise OSError(f"image corrupt: scan_id={scan_id}, kind={kind}")
        return ImageResource(scan_id, kind, "image/png", content)

    def _path(self, scan_id: str, kind: str) -> Path:
        validate_id(scan_id)
        if kind not in ("original", "annotated"):
            raise ValueError("image kind must be original or annotated")
        return self.root / scan_id / f"{kind}.png"
