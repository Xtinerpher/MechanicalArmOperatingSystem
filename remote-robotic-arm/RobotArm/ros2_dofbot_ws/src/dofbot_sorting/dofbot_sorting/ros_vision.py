"""ROS Scan server. Caller confirms pose; this process never accesses motors."""

import argparse
from contextlib import nullcontext
from dataclasses import asdict
import json
import math
from pathlib import Path
import time

import rclpy
from rclpy.executors import ExternalShutdownException, SingleThreadedExecutor
from rclpy.node import Node
from rclpy.utilities import remove_ros_args

from dofbot_info.msg import Detection
from dofbot_info.srv import Scan

from .camera_stream import CameraStream, VerifiedCapture
from .images import FileImageStore
from .scan_safety import CAPTURE_POLICY
from .vision import VisionScanner
from .vision_config import VisionConfig
from .vision_devices import OmModel, OpenCVCamera


class VisionNode(Node):
    def __init__(self, scanner: VisionScanner, *, context=None, namespace="sorting", stream=None):
        super().__init__("sorting_vision", context=context, namespace=namespace)
        self.scanner = scanner
        # The default mutually exclusive group serializes capture/inference.
        self.scan_service = self.create_service(Scan, "scan", self._scan)
        from std_srvs.srv import Trigger
        self.ready_service = self.create_service(Trigger, "vision_ready", self._ready)

        self._last_check = None
        self._stream = stream
        self._preview_frame = None
        if stream is not None:
            from rclpy.qos import qos_profile_sensor_data, QoSProfile
            from sensor_msgs.msg import CompressedImage

            self._preview_type = CompressedImage
            self._preview_publisher = self.create_publisher(
                CompressedImage, "camera_preview",
                QoSProfile(depth=1, reliability=qos_profile_sensor_data.reliability))
            self._preview_timer = self.create_timer(
                0.2, self._preview)

    def _preview(self):
        import cv2

        try:
            frame = self._stream.fresh()
            identity = (frame.stream_id, frame.sequence)
            if identity == self._preview_frame:
                return
            image = self._stream.image(frame)
            height, width = image.shape[:2]
            if width > 640:
                image = cv2.resize(image, (640, max(1, round(height * 640 / width))),
                                   interpolation=cv2.INTER_AREA)
            encoded, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if encoded:
                message = self._preview_type(format="jpeg", data=jpeg.tobytes())
                message.header.stamp.sec, message.header.stamp.nanosec = divmod(
                    frame.received_utc_ns, 1_000_000_000)
                self._preview_publisher.publish(message)
                self._preview_frame = identity
        except (ValueError, cv2.error):
            return

    def _ready(self, request, response):
        from .preprocess import validate_image, rectify_image, prepare_image
        from .vision import parse_candidates
        from .backend_contracts import utc_now
        try:
            capture = self.scanner.verified_capture
            if self._stream is not None:
                if not isinstance(capture, VerifiedCapture):
                    raise ValueError("camera is in read-only preview mode")
                self._stream.fresh()
            if self._last_check is None or time.monotonic() - self._last_check[0] > 2:
                config = self.scanner.config
                image = self.scanner.camera()
                validate_image(image, config.raw_size)
                prepared = prepare_image(rectify_image(image, config.raw_to_image, config.calibration.image_size), config.model_size)
                parse_candidates(self.scanner.inference(prepared.data), prepared.transform,
                                 candidate_threshold=config.candidate_threshold, nms_iou_threshold=config.nms_iou_threshold)
                self._last_check = (time.monotonic(), utc_now())
            response.success = True
            response.message = json.dumps({"checked_at": self._last_check[1],
                "config_sha256": self.scanner.config.sha256, "model_version": self.scanner.model_version,
                "capture_policy": CAPTURE_POLICY if isinstance(capture, VerifiedCapture) else ""})
        except Exception:
            self._last_check = None
            response.success = False
            response.message = "camera/inference preflight failed"
        return response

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
    parser.add_argument("--model", help="required for formal inference")
    parser.add_argument("--image-root", required=True)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--device-id", type=int, default=0)
    parser.add_argument("--mode", choices=("dry-run", "real"), default="dry-run")
    parser.add_argument("--v4l2-helper", help="path to the compiled V4L2 reader")
    parser.add_argument("--camera-device", help="camera device path, defaults to /dev/videoN")
    parser.add_argument("--sharpness-min", type=float, default=80.0,
                        help="minimum Laplacian variance in the calibrated work area")
    parser.add_argument("--preview-only", action="store_true", help="display only, no official scans")
    parser.add_argument("--preview-format", choices=("mjpg", "yuyv"), default="mjpg")
    options = parser.parse_args(remove_ros_args(args=args)[1:])
    try:
        config = VisionConfig.load(options.config)
        if not options.preview_only and (
                config.data["kind"] != "measured" or config.data.get("verified") is not True):
            raise ValueError("camera scans require measured site calibration; synthetic config is offline only")
        if not options.preview_only and not options.model:
            raise ValueError("--model is required for formal inference")
        real = options.mode == "real"
        if real and options.preview_only:
            raise ValueError("real capture and --preview-only cannot be combined")
        if (real or options.preview_only) != bool(options.v4l2_helper):
            raise ValueError("real capture and preview-only mode require --v4l2-helper")
        if not math.isfinite(options.sharpness_min) or options.sharpness_min <= 0:
            raise ValueError("--sharpness-min must be finite and positive")
        if options.v4l2_helper:
            helper = Path(options.v4l2_helper).resolve(strict=True)
            device = options.camera_device or f"/dev/video{options.camera}"
            if not device.startswith("/dev/"):
                raise ValueError("--camera-device must be an absolute path under /dev")
        model = None if options.preview_only else OmModel(options.model, config.model_size, options.device_id)
    except (KeyError, TypeError, ValueError, OSError) as error:
        parser.error(str(error))
    node = None
    executor = None
    stream = hold_client = None
    with model if model is not None else nullcontext():
        if model is not None:
            model.warmup()
        try:
            rclpy.init(args=args)
            capture = None
            camera = OpenCVCamera(options.camera, config.raw_size)
            if options.v4l2_helper:
                stream = CameraStream(helper, device, options.preview_format, config.raw_size)
                stream.start()
                camera = stream.latest_image
            if real:
                from .ros_client import SortingClient
                hold_client = SortingClient()
                capture = VerifiedCapture(stream, hold_client, config, options.sharpness_min)
            elif options.preview_only:
                def capture(*_):
                    raise ValueError("camera is running in read-only preview mode")
            scanner = VisionScanner(camera, model, FileImageStore(options.image_root),
                                    config=config, model_version=model.model_version if model else "preview-only",
                                    verified_capture=capture)
            node = VisionNode(scanner, stream=stream)
            # Ascend ACL context belongs to the thread that loaded and warmed the OM.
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
            if stream is not None:
                stream.close()
            if hold_client is not None:
                hold_client.close()
            rclpy.try_shutdown()


if __name__ == "__main__":
    main()
