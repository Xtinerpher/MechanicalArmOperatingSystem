"""ROS Scan server. Caller confirms pose; this process never accesses motors."""

import argparse
from dataclasses import asdict
import json

import rclpy
from rclpy.executors import ExternalShutdownException, SingleThreadedExecutor
from rclpy.node import Node
from rclpy.utilities import remove_ros_args

from dofbot_info.msg import Detection
from dofbot_info.srv import Scan

from .images import FileImageStore
from .vision import VisionScanner
from .vision_config import VisionConfig
from .vision_devices import OmModel, OpenCVCamera


class VisionNode(Node):
    def __init__(self, scanner: VisionScanner, *, context=None, namespace="sorting"):
        super().__init__("sorting_vision", context=context, namespace=namespace)
        self.scanner = scanner
        # The default mutually exclusive group serializes capture/inference.
        self.scan_service = self.create_service(Scan, "scan", self._scan)

    def _scan(self, request, response):
        result = self.scanner.scan(request.batch_id, request.scan_id)
        for name in ("scan_id", "status", "image_space", "model_version",
                     "original_image_ref", "annotated_image_ref", "reason"):
            setattr(response, name, getattr(result, name))
        response.detections = [Detection(detection_id=item.detection_id, color=item.color,
                                         bbox_px=list(item.bbox_px), score=item.score)
                               for item in result.detections]
        self.get_logger().info(json.dumps(asdict(result), ensure_ascii=False, allow_nan=False))
        return response


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--image-root", required=True)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--device-id", type=int, default=0)
    options = parser.parse_args(remove_ros_args(args=args)[1:])
    try:
        config = VisionConfig.load(options.config)
        if config.data["kind"] != "measured":
            raise ValueError("camera scans require measured site calibration; synthetic config is offline only")
        model = OmModel(options.model, config.model_size, options.device_id)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    node = None
    executor = None
    with model:
        try:
            rclpy.init(args=args)
            scanner = VisionScanner(OpenCVCamera(options.camera, config.raw_size), model,
                                    FileImageStore(options.image_root), config=config,
                                    model_version=model.model_version)
            node = VisionNode(scanner)
            executor = SingleThreadedExecutor(context=node.context)
            executor.add_node(node)
            executor.spin()
        except (KeyboardInterrupt, ExternalShutdownException):
            pass
        finally:
            if executor is not None:
                executor.shutdown(timeout_sec=5)
            if node is not None:
                node.destroy_node()
            rclpy.try_shutdown()


if __name__ == "__main__":
    main()
