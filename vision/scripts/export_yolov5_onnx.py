"""Export the reviewed YOLOv5 checkpoint with the existing course environment."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--weights', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    weights = args.weights.resolve()
    output = args.output_dir.resolve()
    if output.exists():
        raise FileExistsError(output)
    if not weights.is_file():
        raise FileNotFoundError(weights)
    source_hash = hashlib.sha256(weights.read_bytes()).hexdigest()
    code = root / '.tools/model-adapter/app/src/models_adaption/detection/yolov5_deepsort/yolov5_v7/train'
    os.environ['YOLOv5_AUTOINSTALL'] = 'false'
    os.environ['YOLOV5_CONFIG_DIR'] = str(root / '.environment-setup/first-training-20261023/font-cache')
    sys.path.insert(0, str(code))
    sys.path.append(str(root / '.tools/model-adapter/app'))
    import numpy as np
    import onnx
    import onnxruntime as ort
    import torch
    from models.experimental import attempt_load
    from models.yolo import Detect

    torch.set_num_threads(4)
    model = attempt_load(str(weights), device=torch.device('cpu'), inplace=False, fuse=True).eval().float()
    names = dict(model.names)
    assert names == {0: 'red', 1: 'green', 2: 'blue', 3: 'yellow'}, names
    for module in model.modules():
        if isinstance(module, Detect):
            module.inplace = False
            module.dynamic = False
            module.export = True
    sample = torch.zeros(1, 3, 640, 640)
    with torch.no_grad():
        for _ in range(2):
            prediction = model(sample)[0]
    assert list(prediction.shape) == [1, 25200, 9], prediction.shape
    output.mkdir(parents=True)
    target = output / 'fourth180.onnx'
    torch.onnx.export(model, sample, str(target), opset_version=11,
                      input_names=['images'], output_names=['output0'],
                      do_constant_folding=True, dynamic_axes=None)
    graph = onnx.load(str(target))
    onnx.checker.check_model(graph)
    shape = lambda tensor: [int(d.dim_value) for d in tensor.type.tensor_type.shape.dim]
    assert shape(graph.graph.input[0]) == [1, 3, 640, 640]
    # Shape inference supplies static output metadata for older exporters.
    graph = onnx.shape_inference.infer_shapes(graph)
    assert shape(graph.graph.output[0]) == [1, 25200, 9]
    for key, value in {'names': json.dumps(names), 'stride': '32', 'source_sha256': source_hash}.items():
        entry = graph.metadata_props.add()
        entry.key, entry.value = key, value
    onnx.save(graph, str(target))
    session = ort.InferenceSession(str(target), providers=['CPUExecutionProvider'])
    actual = session.run(None, {'images': sample.numpy()})[0]
    assert actual.shape == (1, 25200, 9) and np.isfinite(actual).all()
    np.testing.assert_allclose(actual, prediction.numpy(), rtol=1e-3, atol=2e-3)
    assert hashlib.sha256(weights.read_bytes()).hexdigest() == source_hash
    report = {'weights': str(weights), 'weights_sha256': source_hash,
              'onnx_sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
              'torch': torch.__version__, 'onnx': onnx.__version__, 'onnxruntime': ort.__version__,
              'opset': 11, 'input_name': 'images', 'input_shape': [1, 3, 640, 640],
              'output_shape': [1, 25200, 9], 'class_names': list(names.values()),
              'onnx_checker_passed': True, 'zero_input_allclose_passed': True,
              'zero_input_max_abs_error': float(np.max(np.abs(actual - prediction.numpy()))),
              'atlas_conversion_verified': False}
    (output / 'export_verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
