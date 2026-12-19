from pathlib import Path

import cv2
import numpy as np

from .det_utils import Detection, letterbox, non_max_suppression, scale_coords

LABELS = ("red", "green", "blue", "yellow")
COLORS = ((0, 0, 255), (0, 190, 0), (255, 100, 0), (0, 210, 255))


def preprocess_image(image):
    boxed, ratio, pad = letterbox(image, (640, 640), auto=False)
    tensor = np.ascontiguousarray(
        boxed[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float16
    )
    tensor /= 255.0
    return tensor, ratio, pad


def draw_bbox(image, bbox, color, label):
    x1, y1, x2, y2 = map(round, bbox)
    cv2.rectangle(image, (x1, y1), (x2, y2), color, 2)
    cv2.putText(image, label, (x1, max(18, y1 - 5)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
    return image


def get_labels_from_txt(path):
    labels = [line.strip() for line in Path(path).read_text().splitlines() if line.strip()]
    if tuple(labels) != LABELS:
        raise ValueError(f"Unexpected YOLO class labels in {path}: {labels}")
    return labels


def draw_prediction(image, detections, labels=LABELS):
    for detection in detections:
        color = COLORS[labels.index(detection.color)]
        draw_bbox(image, detection.bbox_px, color,
                  f"{detection.color} {detection.confidence:.2f}")
    return image


class AtlasDetector:
    def __init__(self, model_path=None, session=None, labels_path=None,
                 confidence=0.25, nms_iou=0.45):
        self.labels = get_labels_from_txt(labels_path) if labels_path else list(LABELS)
        if not 0 < confidence < 1 or not 0 < nms_iou < 1:
            raise ValueError("Confidence and IoU must be between 0 and 1")
        if session is None:
            if model_path is None or not Path(model_path).is_file():
                raise ValueError(f"OM model does not exist: {model_path}")
            from ais_bench.infer.interface import InferSession
            session = InferSession(0, str(model_path))
        self.session = session
        self.confidence = confidence
        self.nms_iou = nms_iou
        self.warmed = False

    def warmup(self):
        if not self.warmed:
            warmup = np.zeros((1, 3, 640, 640), dtype=np.float16)
            for _ in range(3):
                self.session.infer([warmup])
            self.warmed = True

    def detect(self, image):
        self.warmup()
        tensor, ratio, pad = preprocess_image(image)
        raw = np.asarray(self.session.infer([tensor])[0])
        if raw.shape != (1, 25200, len(self.labels) + 5):
            raise ValueError(f"Unexpected YOLO output shape: {raw.shape}")
        boxes = non_max_suppression(raw, self.confidence, self.nms_iou)[0]
        coordinates = boxes[:, :4].copy()
        scale_coords((640, 640), coordinates, image.shape, (ratio, pad))
        return [
            Detection(self.labels[int(row[5])], tuple(map(float, box)), float(row[4]))
            for box, row in zip(coordinates, boxes)
            if box[2] > box[0] and box[3] > box[1]
        ]

    def close(self):
        release = getattr(self.session, "free_resource", None)
        if release:
            release()


def infer_image(image, detector):
    detections = detector.detect(image)
    return draw_prediction(image.copy(), detections, detector.labels), detections
