"""No-ROS executable smoke with a fixed image and substitute predictions."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import cv2
import numpy as np

CONFIG = Path(__file__).resolve().parents[1] / "config/vision.synthetic.json"


class VisionEntryTests(unittest.TestCase):
    def test_single_image_command_runs_without_camera_sdk_or_ros(self):
        with tempfile.TemporaryDirectory() as directory:
            image_path = Path(directory, "fixed.png")
            predictions_path = Path(directory, "predictions.npy")
            cv2.imwrite(str(image_path), np.full((480, 640, 3), 40, np.uint8))
            np.save(predictions_path, np.empty((1, 0, 9), np.float32))
            completed = subprocess.run([
                sys.executable, "-m", "dofbot_sorting.vision_check", "--config", str(CONFIG),
                "--input", str(image_path), "--predictions", str(predictions_path),
                "--image-root", str(Path(directory, "scans")),
                "--batch-id", "offline", "--scan-id", "fixture",
            ], capture_output=True, text=True, timeout=10)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(completed.stdout)
            self.assertEqual(result["status"], "OK")
            self.assertTrue(result["model_version"].startswith("fixture-sha256:"))
            self.assertTrue(Path(directory, "scans/fixture/scan.json").is_file())
