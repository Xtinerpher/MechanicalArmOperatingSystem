"""Check deployment box restoration, confidence semantics and class-aware NMS."""
import numpy as np
import pytest

from vision.deployment.infer_atlas import postprocess, preprocess


def detections(*rows):
    raw = np.zeros((1, 25200, 9), dtype=np.float32)
    if rows:
        raw[0, :len(rows)] = rows
    return raw


def test_background_is_explicit_empty():
    assert postprocess(detections(), (480, 640, 3), 1, 0, 80) == []


def test_score_is_objectness_times_class_score():
    raw = detections([100, 100, 40, 40, .5, .4, 0, 0, 0])
    assert postprocess(raw, (640, 640, 3), 1, 0, 0) == []


def test_duplicate_same_class_removed_other_class_preserved():
    raw = detections([100, 100, 40, 40, .9, .9, 0, 0, 0],
                     [100, 100, 40, 40, .8, .9, 0, 0, 0],
                     [100, 100, 40, 40, .7, 0, .9, 0, 0])
    found = postprocess(raw, (640, 640, 3), 1, 0, 0)
    assert [r['color'] for r in found] == ['red', 'green']


def test_letterbox_coordinates_restore_to_original():
    tensor, ratio, dw, dh = preprocess(np.zeros((480, 1280, 3), dtype=np.uint8), np.float32)
    assert tensor.shape == (1, 3, 640, 640)
    raw = detections([150, 250, 100, 60, .9, 0, 0, .9, 0])
    found = postprocess(raw, (480, 1280, 3), ratio, dw, dh)
    np.testing.assert_allclose(found[0]['bbox_px'], [200, 40, 400, 160])


def test_wrong_model_shape_is_rejected():
    with pytest.raises(ValueError, match='Expected finite'):
        postprocess(np.zeros((1, 25200, 85)), (640, 640, 3), 1, 0, 0)
