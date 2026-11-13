"""Read PR #23's create-only scan archive without importing vision or hardware.

The saved configuration, not today's calibration, defines both image spaces.
config_sha256 hashes the original config file bytes; the embedded parsed JSON
cannot reconstruct those bytes, so retain that digest without claiming to verify it.
"""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re

from .backend_contracts import BackendError, identifier, timestamp


class ImageFiles:
    def __init__(self, root, max_bytes=32 * 1024 * 1024):
        self.root, self.max_bytes = Path(root).resolve(), max_bytes

    def _path(self, scan_id, name):
        identifier(scan_id)
        path = (self.root / scan_id / name).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("resource is outside archive")
        return path

    def metadata(self, scan_id):
        path = self._path(scan_id, "scan.json")
        if path.stat().st_size > 1024 * 1024:
            raise ValueError("oversized metadata")
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("metadata must be an object")
        return value

    def png(self, scan_id, kind, width, height):
        from PIL import Image

        path = self._path(scan_id, kind + ".png")
        if path.stat().st_size > self.max_bytes:
            raise ValueError("oversized image")
        data = path.read_bytes()
        with Image.open(BytesIO(data)) as image:
            if image.format != "PNG" or image.size != (width, height):
                raise ValueError("image format/dimensions differ from evidence")
            image.verify()
        return data

    def read_scan(self, batch_id, scan_id, response):
        """response is a plain mapping converted from the correlated ROS Scan reply."""
        meta = self.metadata(scan_id)
        if meta.get("batch_id") != batch_id or meta.get("scan_id") != scan_id:
            raise ValueError("archive ids do not match the request")
        # timings_ms differs legitimately: the reply includes the metadata write.
        for key in ("scan_id", "status", "detections", "image_space", "model_version",
                    "original_image_ref", "annotated_image_ref", "reason"):
            if key not in response or meta.get(key) != response[key]:
                raise ValueError("archive differs from the Scan response")
        for key in ("captured_at", "calibration_version"):
            if key in response and meta.get(key) != response[key]:
                raise ValueError("archive differs from the extended Scan response")
        config = meta["configuration"]
        if not re.fullmatch(r"[0-9a-f]{64}", meta["config_sha256"]):
            raise ValueError("configuration digest missing")
        if (config["image_space"] != meta["image_space"]
                or config["calibration_version"] != meta["calibration_version"]):
            raise ValueError("saved calibration identity differs")
        normalized = {key: meta[key] for key in (
            "batch_id", "scan_id", "status", "reason", "model_version", "calibration_version", "detections")}
        normalized["captured_at"] = timestamp(meta["captured_at"]) if meta.get("captured_at") else None
        for kind, size_key, space_key in (("original", "raw_size", "raw_image_space"),
                                           ("annotated", "image_size", "image_space")):
            ref = meta[kind + "_image_ref"]
            normalized[kind] = None
            if not ref:
                if meta["status"] == "OK":
                    raise ValueError("successful scan must have both images")
                continue
            if ref != f"{scan_id}/{kind}.png":
                raise ValueError("unexpected image reference")
            size, space = config[size_key], config[space_key]
            if (not isinstance(size, list) or len(size) != 2
                    or any(type(v) is not int or v <= 0 for v in size)
                    or not isinstance(space, str) or not space.strip()):
                raise ValueError("saved image contract is invalid")
            data = self.png(scan_id, kind, *size)
            normalized[kind] = {"width": size[0], "height": size[1],
                                "image_space_id": space, "sha256": sha256(data).hexdigest()}
        return normalized, meta

    def load(self, record, kind):
        from PIL import Image, UnidentifiedImageError

        try:
            meta = self.metadata(record["scan_id"])
            if (meta != record["metadata"] or meta.get("batch_id") != record["batch_id"]
                    or meta.get("scan_id") != record["scan_id"]):
                raise ValueError("archive metadata differs from committed record")
            data = self.png(record["scan_id"], kind, record["width"], record["height"])
            if record.get("sha256") and sha256(data).hexdigest() != record["sha256"]:
                raise ValueError("image content changed after archival")
            return data
        except FileNotFoundError:
            raise BackendError("image_not_found", "recorded image or metadata file is missing", 404) from None
        except (OSError, ValueError, KeyError, UnidentifiedImageError, Image.DecompressionBombError):
            raise BackendError("image_invalid", "image is corrupt or differs from the archived scan", 500) from None
