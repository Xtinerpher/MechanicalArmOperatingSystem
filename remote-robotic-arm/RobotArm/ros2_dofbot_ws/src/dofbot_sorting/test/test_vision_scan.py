"""Fixed tensors and real PNG resources at the vision public boundary."""

import tempfile
import unittest
import json
from pathlib import Path

import cv2
import numpy as np

from dofbot_sorting.preprocess import LetterboxTransform
from dofbot_sorting.vision import InferenceOutputError, parse_candidates
from dofbot_sorting.vision import VisionScanner
from dofbot_sorting.images import FileImageStore
from dofbot_sorting.vision_config import VisionConfig

CONFIG = Path(__file__).resolve().parents[1] / "config/vision.synthetic.json"


class ScanTests(unittest.TestCase):
    def test_global_configuration_rejects_singular_geometry_missing_metadata_and_wrong_classes(self):
        from dofbot_sorting.localization import CalibrationError

        template = json.loads(CONFIG.read_text())
        for field, value in (
            ("raw_to_image", [[0, 0, 0]] * 3),
            ("pixel_to_base", [[0, 0, 0]] * 3),
            ("calibration_version", ""), ("raw_size", [640, 0]),
            ("classes", ["green", "red", "blue", "yellow"]),
            ("observing_joints_deg", [90, 90, float("nan"), 90, 90]),
            ("candidate_threshold", float("inf")), ("device", ""),
        ):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                data = dict(template)
                data[field] = value
                path = Path(directory, "bad.json")
                path.write_text(json.dumps(data))
                with self.assertRaises(CalibrationError):
                    VisionConfig.load(path)

    def test_one_out_of_image_candidate_does_not_discard_other_localizable_targets(self):
        from dofbot_sorting.localization import Localizer, LocalizationError

        config = VisionConfig.load(CONFIG)
        predictions = np.array([[
            [10, 180, 40, 40, .9, 1, 0, 0, 0],
            [100, 180, 40, 40, .8, 0, 1, 0, 0],
            [1e9, 180, 40, 40, .7, 0, 0, 1, 0],
        ]], np.float32)
        with tempfile.TemporaryDirectory() as directory:
            result = VisionScanner(lambda: np.zeros((480, 640, 3), np.uint8),
                                   lambda tensor: predictions, FileImageStore(directory),
                                   config=config, model_version="fixture").scan("batch", "mixed")
            self.assertEqual(result.status, "OK")
            self.assertEqual(len(result.detections), 3)
            self.assertEqual(result.detections[0].bbox_px, (-10, 80, 30, 120))
            localizer = Localizer(config.calibration)
            with self.assertRaises(LocalizationError):
                localizer.localize(result.detections[0].bbox_px, result.image_space)
            point = localizer.localize(result.detections[1].bbox_px, result.image_space)
            self.assertEqual((point.x, point.y, point.z), (-110, 50, 30))


    def test_write_failures_never_return_candidates_and_preserve_completed_references(self):
        config = VisionConfig.load(CONFIG)
        image = np.zeros((480, 640, 3), np.uint8)
        predictions = np.array([[[100, 180, 40, 40, .9, 1, 0, 0, 0]]], np.float32)

        class FailingStore(FileImageStore):
            def save_image(self, scan_id, kind, image):
                if kind == fault:
                    raise OSError("disk full: " + kind)
                return super().save_image(scan_id, kind, image)

            def save_record(self, scan_id, record):
                if fault == "metadata":
                    raise OSError("disk full: metadata")
                return super().save_record(scan_id, record)

        for fault in ("original", "annotated", "metadata"):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as directory:
                result = VisionScanner(lambda: image, lambda tensor: predictions,
                                       FailingStore(directory), config=config,
                                       model_version="fixture").scan("batch", "failed")
                self.assertEqual(result.status, "IMAGE_SAVE_ERROR")
                self.assertEqual(result.detections, ())
                self.assertIn("disk full", result.reason)
                self.assertEqual(bool(result.original_image_ref), fault != "original")
                self.assertEqual(bool(result.annotated_image_ref), fault == "metadata")

    def test_unique_scan_resources_survive_restart_and_missing_resources_do_not_fall_back(self):
        config = VisionConfig.load(CONFIG)
        captures = []

        def capture():
            captures.append(1)
            return np.full((480, 640, 3), len(captures), np.uint8)

        with tempfile.TemporaryDirectory() as directory:
            store = FileImageStore(directory)
            scanner = VisionScanner(capture, lambda tensor: np.empty((1, 0, 9), np.float32),
                                    store, config=config, model_version="fixture")
            scanner.scan("batch", "first")
            scanner.scan("batch", "second")
            original = store.read("first", "original").image_bytes
            self.assertNotEqual(original, store.read("second", "original").image_bytes)
            restarted = VisionScanner(capture, scanner.inference, FileImageStore(directory),
                                      config=config, model_version="fixture")
            self.assertEqual(restarted.scan("other-batch", "first").status, "IMAGE_SAVE_ERROR")
            self.assertEqual(len(captures), 2)
            self.assertEqual(store.read("first", "original").image_bytes, original)
            with self.assertRaises(FileNotFoundError):
                store.read("missing", "original")
            Path(directory, "second/annotated.png").unlink()
            with self.assertRaises(FileNotFoundError):
                store.read("second", "annotated")
            Path(directory, "second/original.png").write_bytes(b"")
            with self.assertRaisesRegex(OSError, "corrupt.*second"):
                store.read("second", "original")
            for scan_id, kind in (("../first", "original"), ("first", "preview")):
                with self.assertRaises(ValueError):
                    store.read(scan_id, kind)
    def test_capture_and_inference_failures_keep_distinct_status_and_available_evidence(self):
        config = VisionConfig.load(CONFIG)

        def fail():
            raise RuntimeError("camera offline")

        for camera, inference, status in (
            (fail, lambda tensor: None, "CAPTURE_ERROR"),
            (lambda: np.zeros((480, 640, 3), np.uint8), lambda tensor: None, "INFERENCE_ERROR"),
            (lambda: np.zeros((240, 320, 3), np.uint8), lambda tensor: None, "CAPTURE_ERROR"),
        ):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                result = VisionScanner(camera, inference, FileImageStore(directory), config=config,
                                       model_version="fixture").scan("batch", "failed")
                self.assertEqual(result.status, status)
                self.assertEqual(result.detections, ())
                self.assertTrue(result.reason)
                self.assertEqual(bool(result.original_image_ref), status == "INFERENCE_ERROR")
                self.assertFalse(result.annotated_image_ref)
                record = json.loads(Path(directory, "failed/scan.json").read_text())
                self.assertEqual(record["status"], status)

    def test_scan_rectifies_before_inference_and_draws_in_calibration_space(self):
        from dofbot_sorting.localization import Localizer

        with tempfile.TemporaryDirectory() as directory:
            data = json.loads(CONFIG.read_text())
            data["image_size"] = [320, 240]
            data["raw_to_image"] = [[.5, 0, 0], [0, .5, 0], [0, 0, 1]]
            path = Path(directory, "config.json")
            path.write_text(json.dumps(data))
            config = VisionConfig.load(path)
            image = np.full((480, 640, 3), (10, 20, 30), np.uint8)
            seen = []

            def infer(tensor):
                seen.append(tensor)
                return np.array([[[100, 180, 40, 40, .9, 1, 0, 0, 0]]], np.float32)

            store = FileImageStore(Path(directory, "scans"))
            result = VisionScanner(lambda: image, infer, store, config=config,
                                   model_version="fixture").scan("batch", "scan")
            self.assertEqual(result.status, "OK")
            self.assertEqual(result.detections[0].bbox_px, (40, 40, 60, 60))
            self.assertEqual(seen[0].shape, (1, 3, 640, 640))
            annotated = cv2.imdecode(np.frombuffer(store.read("scan", "annotated").image_bytes,
                                                  np.uint8), cv2.IMREAD_COLOR)
            self.assertEqual(annotated.shape, (240, 320, 3))
            np.testing.assert_array_equal(annotated[40, 40], [0, 0, 255])
            point = Localizer(config.calibration).localize(result.detections[0].bbox_px,
                                                         result.image_space)
            self.assertEqual((point.x, point.y, point.z), (-135, 25, 30))

    def test_empty_scan_saves_decodable_original_and_calibrated_evidence(self):
        config = VisionConfig.load(CONFIG)
        image = np.full((480, 640, 3), (10, 20, 30), np.uint8)
        with tempfile.TemporaryDirectory() as directory:
            store = FileImageStore(directory)
            scanner = VisionScanner(lambda: image, lambda tensor: np.empty((1, 0, 9), np.float32),
                                    store, config=config, model_version="fixture-v1")
            result = scanner.scan("batch-1", "empty-1")
            self.assertEqual(result.status, "OK")
            self.assertEqual(result.detections, ())
            self.assertEqual(result.scan_id, "empty-1")
            self.assertEqual(result.image_space, config.calibration.image_space)
            for kind, reference in (("original", result.original_image_ref),
                                    ("annotated", result.annotated_image_ref)):
                resource = store.read("empty-1", kind)
                self.assertEqual(resource.scan_id, "empty-1")
                self.assertEqual(resource.media_type, "image/png")
                self.assertEqual(resource.image_bytes, Path(directory, reference).read_bytes())
                decoded = cv2.imdecode(np.frombuffer(resource.image_bytes, np.uint8), cv2.IMREAD_COLOR)
                np.testing.assert_array_equal(decoded, image)
            record = json.loads(Path(directory, "empty-1/scan.json").read_text())
            self.assertEqual(record["batch_id"], "batch-1")
            self.assertEqual(record["calibration_version"], config.calibration.version)
            self.assertEqual(record["model_version"], "fixture-v1")
            self.assertGreater(record["timings_ms"]["total"], 0)


class DetectorTests(unittest.TestCase):
    def test_empty_tensor_is_valid_but_invalid_outputs_never_become_empty_success(self):
        transform = LetterboxTransform.from_sizes(640, 480, 640, 640)
        self.assertEqual(parse_candidates(np.empty((1, 0, 9), np.float32), transform), [])
        good = np.array([[[100, 180, 40, 40, .9, 1, 0, 0, 0]]], np.float32)
        malformed = [None, {}, [], np.zeros((1, 10, 85), np.float32), good.astype(np.float64)]
        for column, value in ((0, np.nan), (1, np.inf), (2, 0), (4, 1.01), (8, -.1)):
            bad = good.copy()
            bad[0, 0, column] = value
            malformed.append(bad)
        for output in malformed:
            with self.subTest(output=output):
                with self.assertRaises(InferenceOutputError):
                    parse_candidates(output, transform)

    def test_raw_four_class_predictions_apply_confidence_nms_and_preserve_objects(self):
        transform = LetterboxTransform.from_sizes(640, 480, 640, 640)
        predictions = np.array([[
            [100, 180, 40, 40, 0.9, 1, 0, 0, 0],
            [101, 181, 40, 40, 0.8, 1, 0, 0, 0],
            [300, 180, 40, 40, 0.9, 1, 0, 0, 0],
            [100, 180, 40, 40, 0.8, 0, 1, 0, 0],
            [500, 180, 40, 40, 0.4, 0, 0, 0.5, 0],
        ]], dtype=np.float32)
        candidates = parse_candidates(predictions, transform)
        self.assertEqual([c.color for c in candidates], ["red", "red", "green", "blue"])
        self.assertEqual(candidates[0].bbox_px, (80, 80, 120, 120))
        self.assertAlmostEqual(candidates[-1].score, 0.2)
        self.assertFalse(candidates[-1].is_reliable(0.5))
        self.assertEqual(len({c.detection_id for c in candidates}), 4)
