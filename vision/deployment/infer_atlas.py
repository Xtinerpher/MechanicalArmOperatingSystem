"""Run vision inference only; no arm connections or motion commands."""
import argparse
import json
from pathlib import Path
import time

import cv2
import numpy as np

NAMES = ['red', 'green', 'blue', 'yellow']
COLORS = [(0, 0, 255), (0, 190, 0), (255, 100, 0), (0, 210, 255)]


def preprocess(image, dtype):
    height, width = image.shape[:2]
    ratio = min(640 / height, 640 / width)
    scaled = (round(width * ratio), round(height * ratio))
    dw, dh = (640 - scaled[0]) / 2, (640 - scaled[1]) / 2
    if (width, height) != scaled:
        image = cv2.resize(image, scaled, interpolation=cv2.INTER_LINEAR)
    image = cv2.copyMakeBorder(image, round(dh - .1), round(dh + .1),
                              round(dw - .1), round(dw + .1), cv2.BORDER_CONSTANT,
                              value=(114, 114, 114))
    tensor = np.ascontiguousarray(image[:, :, ::-1].transpose(2, 0, 1)[None], dtype=dtype)
    tensor /= 255.0
    return tensor, ratio, dw, dh


def postprocess(raw, image_shape, ratio, dw, dh, confidence=.25, nms_iou=.45):
    raw = np.asarray(raw, dtype=np.float32)
    if raw.shape != (1, 25200, 9) or not np.isfinite(raw).all():
        raise ValueError('Expected finite YOLOv5 output [1,25200,9], got ' + str(raw.shape))
    candidates = raw[0][raw[0, :, 4] > confidence]
    if not len(candidates):
        return []
    scores = candidates[:, 5:] * candidates[:, 4:5]
    classes = np.argmax(scores, axis=1)
    best = scores[np.arange(len(scores)), classes]
    mask = best > confidence
    candidates, best, classes = candidates[mask], best[mask], classes[mask]
    boxes = np.empty((len(candidates), 4), dtype=np.float32)
    boxes[:, :2] = candidates[:, :2] - candidates[:, 2:4] / 2
    boxes[:, 2:] = candidates[:, :2] + candidates[:, 2:4] / 2
    order = np.argsort(-best, kind='stable')[:30000]
    kept = []
    while len(order) and len(kept) < 1000:
        index = int(order[0])
        kept.append(index)
        remaining = order[1:]
        intersection = np.maximum(0, np.minimum(boxes[index, 2:], boxes[remaining, 2:]) -
                                  np.maximum(boxes[index, :2], boxes[remaining, :2])).prod(axis=1)
        area = np.maximum(0, boxes[:, 2:] - boxes[:, :2]).prod(axis=1)
        iou = intersection / np.maximum(area[index] + area[remaining] - intersection, 1e-7)
        order = remaining[(classes[remaining] != classes[index]) | (iou <= nms_iou)]
    height, width = image_shape[:2]
    result = []
    for index in kept:
        box = boxes[index].copy()
        box[[0, 2]] = np.clip((box[[0, 2]] - dw) / ratio, 0, width)
        box[[1, 3]] = np.clip((box[[1, 3]] - dh) / ratio, 0, height)
        result.append({'color': NAMES[int(classes[index])], 'bbox_px': box.astype(float).tolist(),
                       'score': float(best[index]), 'method': 'yolov5s_v7', 'class_id': int(classes[index])})
    return result


def load_image(path):
    image = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError('Cannot decode image: ' + str(path))
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', type=Path, default=Path('output/fourth180_bs1.om'))
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--input', type=Path, help='One image or directory of images')
    source.add_argument('--camera', type=int, help='Explicit camera index; never connects to the arm')
    parser.add_argument('--frames', type=int, default=1, help='Number of camera frames to save and infer')
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--backend', choices=['atlas', 'onnx'], default='atlas')
    parser.add_argument('--device-id', type=int, default=0)
    parser.add_argument('--confidence', type=float, default=.25)
    parser.add_argument('--nms-iou', type=float, default=.45)
    args = parser.parse_args()
    if not (0 < args.confidence < 1 and 0 < args.nms_iou < 1) or args.frames < 1:
        parser.error('Use confidence and NMS IoU between 0 and 1, and positive frames')
    if not args.model.is_file():
        raise FileNotFoundError(args.model)
    if args.output_dir.exists():
        raise FileExistsError('Choose a new output directory: ' + str(args.output_dir))
    images = []
    if args.input is not None:
        images = sorted(p for p in args.input.iterdir() if p.suffix.lower() in {'.jpg', '.jpeg', '.png'}) if args.input.is_dir() else [args.input]
        if not images or any(not p.is_file() for p in images):
            raise ValueError('No valid input image files')
    if args.backend == 'atlas':
        from ais_bench.infer.interface import InferSession
        session = InferSession(args.device_id, str(args.model))
        infer = lambda tensor: session.infer([tensor])[0]
        dtype = np.float16
    else:
        import onnxruntime as ort
        session = ort.InferenceSession(str(args.model), providers=['CPUExecutionProvider'])
        infer = lambda tensor: session.run(None, {'images': tensor})[0]
        dtype = np.float32
    args.output_dir.mkdir(parents=True)
    print('Vision only; backend=' + args.backend + '; no arm commands', flush=True)
    # Fixed-shape inference is synchronous through this InferSession call.
    for _ in range(3):
        infer(np.zeros((1, 3, 640, 640), dtype=dtype))
    capture = None
    results = []
    try:
        if args.camera is not None:
            capture = cv2.VideoCapture(args.camera)
            if not capture.isOpened():
                raise RuntimeError('Cannot open camera ' + str(args.camera))
        count = len(images) if args.input is not None else args.frames
        for index in range(count):
            if capture is None:
                path = images[index]
                image = load_image(path)
                label = path.name
            else:
                ok, image = capture.read()
                if not ok or image is None:
                    raise RuntimeError('Camera frame read failed; no detection result produced')
                label = f'camera_{index:06d}.jpg'
                ok, encoded = cv2.imencode('.jpg', image)
                if not ok:
                    raise RuntimeError('Cannot encode camera frame')
                encoded.tofile(str(args.output_dir / label))
            tensor, ratio, dw, dh = preprocess(image, dtype)
            start = time.perf_counter()
            raw = infer(tensor)
            inference_ms = (time.perf_counter() - start) * 1000
            detections = postprocess(raw, image.shape, ratio, dw, dh, args.confidence, args.nms_iou)
            record = {'scan_id': f'{args.output_dir.name}_{index:06d}', 'image': label,
                      'status': 'detected' if detections else 'no_target',
                      'width': image.shape[1], 'height': image.shape[0], 'detections': detections,
                      'bbox_kind': 'colored_top_face', 'bbox_format': 'xyxy', 'inference_call_ms': inference_ms}
            with (args.output_dir / (label + '.json')).open('x', encoding='utf-8') as stream:
                json.dump(record, stream, ensure_ascii=False, indent=2)
            drawn = image.copy()
            for detection in detections:
                x1, y1, x2, y2 = [round(v) for v in detection['bbox_px']]
                color = COLORS[detection['class_id']]
                cv2.rectangle(drawn, (x1, y1), (x2, y2), color, max(2, image.shape[1] // 500))
                cv2.putText(drawn, f"{detection['color']} {detection['score']:.3f}",
                            (x1, max(20, y1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, max(.6, image.shape[1] / 2200), color, 2)
            ok, encoded = cv2.imencode('.jpg', drawn)
            if not ok:
                raise RuntimeError('Cannot encode annotated image')
            encoded.tofile(str(args.output_dir / (label + '_annotated.jpg')))
            results.append(record)
            print(json.dumps(record, ensure_ascii=False), flush=True)
    finally:
        if capture is not None:
            capture.release()
        if args.backend == 'atlas':
            session.free_resource()
    with (args.output_dir / 'results.json').open('x', encoding='utf-8') as stream:
        json.dump(results, stream, ensure_ascii=False, indent=2)
    print('Results saved: ' + str(args.output_dir.resolve()), flush=True)


if __name__ == '__main__':
    main()
