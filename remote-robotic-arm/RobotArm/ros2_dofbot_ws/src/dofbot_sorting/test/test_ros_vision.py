"""Generated Scan service with real image storage and substitute peripherals."""

from pathlib import Path
import tempfile
import subprocess
from threading import Thread
import unittest
from uuid import uuid4

try:
    import rclpy
except ModuleNotFoundError as error:
    if error.name != "rclpy":
        raise
    rclpy = None


@unittest.skipIf(rclpy is None, "Humble vision integration runs in Docker")
class RosVisionTests(unittest.TestCase):
    def test_installed_camera_entry_rejects_synthetic_calibration_before_devices(self):
        config = Path(__file__).resolve().parents[1] / "config/vision.synthetic.json"
        with tempfile.TemporaryDirectory() as directory:
            completed = subprocess.run([
                "ros2", "run", "dofbot_sorting", "sorting_vision", "--config", str(config),
                "--model", str(Path(directory, "missing.om")), "--image-root", directory,
            ], capture_output=True, text=True, timeout=10)
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("require measured site calibration", completed.stderr)

    def test_scan_returns_generated_candidates_and_explicit_failure_over_dds(self):
        import numpy as np
        from rclpy.context import Context
        from rclpy.executors import SingleThreadedExecutor
        from dofbot_info.srv import Scan
        from dofbot_sorting.images import FileImageStore
        from dofbot_sorting.ros_client import SortingClient
        from dofbot_sorting.ros_vision import VisionNode
        from dofbot_sorting.vision import VisionScanner
        from dofbot_sorting.vision_config import VisionConfig

        context = Context()
        rclpy.init(context=context)
        namespace = "vision_test_" + uuid4().hex
        config = VisionConfig.load(Path(__file__).resolve().parents[1] / "config/vision.synthetic.json")
        with tempfile.TemporaryDirectory() as directory:
            store = FileImageStore(directory)
            predictions = iter((
                np.array([[[100, 180, 40, 40, .9, 1, 0, 0, 0]]], np.float32),
                np.empty((1, 0, 9), np.float32), None,
            ))
            scanner = VisionScanner(lambda: np.zeros((480, 640, 3), np.uint8),
                                    lambda tensor: next(predictions), store,
                                    config=config, model_version="dds-fixture-v1")
            node = VisionNode(scanner, context=context, namespace=namespace)
            executor = SingleThreadedExecutor(context=context)
            executor.add_node(node)
            thread = Thread(target=executor.spin)
            thread.start()
            client = SortingClient(context=context, namespace=namespace)
            try:
                result = client.scan(Scan.Request(batch_id="batch", scan_id="first"))
                self.assertEqual(result.scan_id, "first")
                self.assertEqual(result.status, "OK")
                self.assertEqual(result.model_version, "dds-fixture-v1")
                self.assertEqual(result.image_space, config.calibration.image_space)
                self.assertEqual(result.detections[0].color, "red")
                self.assertEqual(list(result.detections[0].bbox_px), [80, 80, 120, 120])
                self.assertTrue(store.read("first", "annotated").image_bytes)
                empty = client.scan(Scan.Request(batch_id="batch", scan_id="empty"))
                self.assertEqual(empty.status, "OK")
                self.assertEqual(len(empty.detections), 0)
                self.assertTrue(empty.original_image_ref and empty.annotated_image_ref)
                failed = client.scan(Scan.Request(batch_id="batch", scan_id="failed"))
                self.assertEqual(failed.status, "INFERENCE_ERROR")
                self.assertTrue(failed.reason and failed.original_image_ref)
                self.assertFalse(failed.annotated_image_ref)
                duplicate = client.scan(Scan.Request(batch_id="batch", scan_id="first"))
                self.assertEqual(duplicate.status, "IMAGE_SAVE_ERROR")
            finally:
                client.close()
                self.assertTrue(executor.shutdown(timeout_sec=5))
                thread.join(timeout=5)
                node.destroy_node()
                context.shutdown()
                self.assertFalse(thread.is_alive())
