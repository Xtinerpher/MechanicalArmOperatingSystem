"""The real runtime boundary uses a substitute SDK in ordinary CI."""

from pathlib import Path
from types import ModuleType, SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from dofbot_sorting.vision_devices import OmModel
from dofbot_sorting.images import FileImageStore
from dofbot_sorting.vision import VisionScanner
from dofbot_sorting.vision_config import VisionConfig


class OmModelTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name, "fixture.om")
        self.path.write_bytes(b"substitute model, never executed")
        self.fp16 = object()
        self.descriptor_input = SimpleNamespace(shape=[1, 3, 2, 2], datatype=self.fp16)
        self.descriptor_output = SimpleNamespace(shape=[1, 1, 9], datatype=self.fp16)
        self.native_output = np.array([[[1, 1, 1, 1, .75, .5, 0, 0, 0]]], np.float16)
        self.feeds = []
        self.releases = []
        self.cleanup_error = None
        self.inference_error = None
        owner = self

        class Session:
            def __init__(self, device_id, path):
                pass

            def get_inputs(self):
                return [owner.descriptor_input]

            def get_outputs(self):
                return [owner.descriptor_output]

            def infer(self, feeds):
                owner.feeds.append(feeds[0])
                if owner.inference_error:
                    raise owner.inference_error
                return [owner.native_output]

            def finalize(self):
                owner.releases.append(1)
                if owner.cleanup_error:
                    raise owner.cleanup_error

        interface = ModuleType("ais_bench.infer.interface")
        interface.InferSession = Session
        native = ModuleType("aclruntime")
        native.dtype = SimpleNamespace(float16=self.fp16)
        self.sdk = patch.dict("sys.modules", {
            "ais_bench.infer.interface": interface, "aclruntime": native,
        })
        self.sdk.start()
        self.addCleanup(self.sdk.stop)

    def test_task17_warmup_runs_three_zero_frames_before_serving(self):
        with OmModel(self.path, (2, 2)) as model:
            model.warmup()
            self.assertEqual(len(self.feeds), 3)
            self.assertTrue(all(not frame.any() for frame in self.feeds))
        self.assertEqual(len(self.releases), 1)

    def test_fp32_application_tensor_uses_contiguous_fp16_native_io_and_finalizes_once(self):
        model = OmModel(self.path, (2, 2))
        source = (np.arange(12, dtype=np.float32).reshape(1, 3, 2, 2) / 16)[:, :, :, ::-1]
        before = source.copy()
        output = model(source)
        self.assertEqual(self.feeds[0].dtype, np.float16)
        self.assertTrue(self.feeds[0].flags.c_contiguous)
        self.assertEqual(output.dtype, np.float32)
        np.testing.assert_array_equal(output[0, 0], [1, 1, 1, 1, .75, .5, 0, 0, 0])
        np.testing.assert_array_equal(source, before)
        np.testing.assert_array_equal(self.feeds[0], source)
        model.close()
        model.close()
        self.assertEqual(self.releases, [1])

    def test_model_or_runtime_errors_are_visible_scan_failures_with_original_image(self):
        config = VisionConfig.load(Path(__file__).resolve().parents[1] / "config/vision.synthetic.json")
        for fault in ("input_dtype", "output_shape", "runtime_dtype", "runtime_shape", "nonfinite", "sdk"):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as directory:
                self.descriptor_input.shape = [1, 3, 640, 640]
                self.descriptor_input.datatype = self.fp16
                self.descriptor_output.shape = [1, 1, 9]
                self.native_output = np.array([[[100, 180, 40, 40, .9, 1, 0, 0, 0]]], np.float16)
                self.inference_error = None
                if fault == "input_dtype":
                    self.descriptor_input.datatype = object()
                elif fault == "output_shape":
                    self.descriptor_output.shape = [1, 1, 85]
                elif fault == "runtime_dtype":
                    self.native_output = self.native_output.astype(np.float32)
                elif fault == "runtime_shape":
                    self.native_output = np.zeros((1, 2, 9), np.float16)
                elif fault == "nonfinite":
                    self.native_output[0, 0, 0] = np.nan
                else:
                    self.inference_error = RuntimeError("device inference failed")
                with OmModel(self.path, config.model_size) as model:
                    scanner = VisionScanner(lambda: np.zeros((480, 640, 3), np.uint8), model,
                                            FileImageStore(directory), config=config,
                                            model_version=model.model_version)
                    result = scanner.scan("batch", "failed")
                self.assertEqual(result.status, "INFERENCE_ERROR")
                self.assertEqual(result.detections, ())
                self.assertTrue(result.reason and result.original_image_ref)
                self.assertFalse(result.annotated_image_ref)
        model.close()
        self.assertEqual(self.releases, [1] * 6)

    def test_bad_metadata_reports_original_error_even_if_cleanup_also_fails(self):
        self.descriptor_input.shape = [1, 3, 640, 640]
        self.cleanup_error = RuntimeError("native cleanup failed")
        model = OmModel(self.path, (2, 2))
        with self.assertRaisesRegex(ValueError, "NCHW input"):
            model(np.zeros((1, 3, 2, 2), np.float32))
        self.assertEqual(self.releases, [1])
        model.close()

    def test_fp16_rounding_remains_visible_after_output_is_promoted_to_fp32(self):
        self.native_output[0, 0, 4] = .9
        with OmModel(self.path, (2, 2)) as model:
            result = model(np.full((1, 3, 2, 2), .1, np.float32))
        self.assertEqual(float(self.feeds[0][0, 0, 0, 0]), 0.0999755859375)
        self.assertEqual(float(result[0, 0, 4]), 0.89990234375)

    def test_cleanup_failure_prevents_a_successful_context_exit_and_is_not_repeated(self):
        self.cleanup_error = RuntimeError("native cleanup failed")
        with self.assertRaisesRegex(RuntimeError, "native cleanup failed"):
            with OmModel(self.path, (2, 2)) as model:
                model(np.zeros((1, 3, 2, 2), np.float32))
        model.close()
        self.assertEqual(self.releases, [1])

    def test_invalid_application_tensor_is_rejected_before_inference(self):
        for tensor in (np.zeros((1, 3, 2, 2), np.float16),
                       np.zeros((1, 3, 3, 2), np.float32),
                       np.full((1, 3, 2, 2), np.nan, np.float32),
                       np.full((1, 3, 2, 2), 256, np.float32)):
            with self.subTest(tensor=tensor):
                model = OmModel(self.path, (2, 2))
                try:
                    with self.assertRaisesRegex(ValueError, "application input"):
                        model(tensor)
                finally:
                    model.close()
        self.assertEqual(self.feeds, [])

    def test_model_context_preserves_primary_error_when_cleanup_also_fails(self):
        self.cleanup_error = RuntimeError("native cleanup failed")
        with self.assertRaisesRegex(ValueError, "primary error"):
            with OmModel(self.path, (2, 2)) as model:
                model(np.zeros((1, 3, 2, 2), np.float32))
                raise ValueError("primary error")
        self.assertEqual(self.releases, [1])
        model.close()
