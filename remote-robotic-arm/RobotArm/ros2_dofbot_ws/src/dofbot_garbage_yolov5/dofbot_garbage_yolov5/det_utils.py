from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Detection:
    color: str
    bbox_px: tuple
    confidence: float

    @property
    def center(self):
        x1, y1, x2, y2 = self.bbox_px
        return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)


def letterbox(image, new_shape=(640, 640), color=(114, 114, 114),
              auto=True, scale_fill=False, scaleup=True, stride=64):
    height, width = image.shape[:2]
    if isinstance(new_shape, int):
        new_shape = (new_shape, new_shape)
    ratio = min(new_shape[0] / height, new_shape[1] / width)
    if not scaleup:
        ratio = min(ratio, 1.0)
    resized = (round(width * ratio), round(height * ratio))
    dw = new_shape[1] - resized[0]
    dh = new_shape[0] - resized[1]
    if auto:
        dw %= stride
        dh %= stride
    elif scale_fill:
        dw = dh = 0
        resized = (new_shape[1], new_shape[0])
        ratio = (new_shape[1] / width, new_shape[0] / height)
    dw /= 2
    dh /= 2
    if (width, height) != resized:
        image = cv2.resize(image, resized, interpolation=cv2.INTER_LINEAR)
    top, bottom = round(dh - 0.1), round(dh + 0.1)
    left, right = round(dw - 0.1), round(dw + 0.1)
    image = cv2.copyMakeBorder(image, top, bottom, left, right,
                               cv2.BORDER_CONSTANT, value=color)
    return image, ratio, (dw, dh)


def xyxy2xywh(boxes):
    boxes = np.asarray(boxes).copy()
    x1, y1 = boxes[..., 0].copy(), boxes[..., 1].copy()
    x2, y2 = boxes[..., 2].copy(), boxes[..., 3].copy()
    boxes[..., 0] = (x1 + x2) / 2
    boxes[..., 1] = (y1 + y2) / 2
    boxes[..., 2] = x2 - x1
    boxes[..., 3] = y2 - y1
    return boxes


def xywh2xyxy(boxes):
    boxes = np.asarray(boxes).copy()
    x, y = boxes[..., 0].copy(), boxes[..., 1].copy()
    width, height = boxes[..., 2].copy(), boxes[..., 3].copy()
    boxes[..., 0] = x - width / 2
    boxes[..., 1] = y - height / 2
    boxes[..., 2] = x + width / 2
    boxes[..., 3] = y + height / 2
    return boxes


def clip_coords(boxes, image_shape):
    height, width = image_shape[:2]
    boxes[..., [0, 2]] = boxes[..., [0, 2]].clip(0, width)
    boxes[..., [1, 3]] = boxes[..., [1, 3]].clip(0, height)
    return boxes


def scale_coords(image_shape, boxes, original_shape, ratio_pad=None):
    if ratio_pad is None:
        gain = min(image_shape[0] / original_shape[0],
                   image_shape[1] / original_shape[1])
        pad = ((image_shape[1] - original_shape[1] * gain) / 2,
               (image_shape[0] - original_shape[0] * gain) / 2)
    else:
        gain, pad = ratio_pad
    boxes[..., [0, 2]] -= pad[0]
    boxes[..., [1, 3]] -= pad[1]
    boxes[..., :4] /= gain
    return clip_coords(boxes, original_shape)


def non_max_suppression(prediction, conf_thres=0.25, iou_thres=0.45,
                        classes=None, max_det=1000):
    prediction = np.asarray(prediction, dtype=np.float32)
    if prediction.ndim != 3 or prediction.shape[0] < 1 or prediction.shape[2] < 6:
        raise ValueError("YOLO output must have shape [batch, boxes, 5 + classes]")
    if not np.isfinite(prediction).all():
        raise ValueError("YOLO output contains non-finite values")
    if not 0 < conf_thres < 1 or not 0 < iou_thres < 1:
        raise ValueError("confidence and IoU thresholds must be between 0 and 1")

    output = []
    for rows in prediction:
        candidates = rows[rows[:, 4] > conf_thres]
        if not len(candidates):
            output.append(np.empty((0, 6), dtype=np.float32))
            continue
        class_scores = candidates[:, 5:] * candidates[:, 4:5]
        class_ids = class_scores.argmax(axis=1)
        scores = class_scores[np.arange(len(candidates)), class_ids]
        keep = scores > conf_thres
        candidates, class_ids, scores = candidates[keep], class_ids[keep], scores[keep]
        if classes is not None:
            keep = np.isin(class_ids, classes)
            candidates, class_ids, scores = candidates[keep], class_ids[keep], scores[keep]
        if not len(candidates):
            output.append(np.empty((0, 6), dtype=np.float32))
            continue

        boxes = np.empty((len(candidates), 4), dtype=np.float32)
        boxes[:, :2] = candidates[:, :2] - candidates[:, 2:4] / 2
        boxes[:, 2:] = candidates[:, :2] + candidates[:, 2:4] / 2
        order = np.argsort(-scores, kind="stable")[:30000]
        selected = []
        while len(order) and len(selected) < max_det:
            index = int(order[0])
            selected.append(index)
            remaining = order[1:]
            if not len(remaining):
                break
            same_class = class_ids[remaining] == class_ids[index]
            intersection = np.maximum(
                0, np.minimum(boxes[index, 2:], boxes[remaining, 2:])
                - np.maximum(boxes[index, :2], boxes[remaining, :2])
            ).prod(axis=1)
            area = np.maximum(0, boxes[:, 2:] - boxes[:, :2]).prod(axis=1)
            iou = intersection / np.maximum(
                area[index] + area[remaining] - intersection, 1e-7
            )
            order = remaining[~same_class | (iou <= iou_thres)]
        selected = np.asarray(selected, dtype=np.int64)
        rows = np.column_stack((boxes[selected], scores[selected], class_ids[selected]))
        sort_order = np.lexsort((rows[:, 5], -rows[:, 4]))
        output.append(rows[sort_order])
    return output


def nms(prediction, conf_thres=0.25, iou_thres=0.45, classes=None, max_det=1000):
    return non_max_suppression(prediction, conf_thres, iou_thres, classes, max_det)
