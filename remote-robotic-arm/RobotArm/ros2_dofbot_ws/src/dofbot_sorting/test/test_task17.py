"""Compare the integrated path with Task 17 calibration and geometry."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from dofbot_garbage_yolov5 import geometry
from dofbot_sorting.localization import CalibrationError, LocalizationError, Localizer
from dofbot_sorting.preprocess import rectify_image
from dofbot_sorting.runtime_config import load_motion, match_profiles
from dofbot_sorting.vision_config import VisionConfig


SRC = Path(__file__).resolve().parents[2]
CONFIG = SRC / 'dofbot_sorting/config'
TASK17 = SRC / 'dofbot_garbage_yolov5/config'
CAMERA = SRC.parents[1] / 'Camera_Cal/config'


class Task17Tests(unittest.TestCase):
    def test_profiles_and_rectification(self):
        vision = VisionConfig.load(CONFIG / 'vision.task17.json')
        motion, _, profile = load_motion(CONFIG / 'motion.task17.json')
        match_profiles(vision, motion, profile)
        xy, threshold = geometry.read_XYT(CAMERA / 'XYT_config.txt')
        self.assertEqual(list(motion.observation_joints_deg), xy + [0, 0, 90])
        self.assertEqual(vision.data['xyt_threshold'], threshold)
        image = np.random.default_rng(17).integers(256, size=(480, 640, 3), dtype=np.uint8)
        expected = geometry.Perspective_transform(geometry.read_dp(CAMERA / 'dp.bin'), image)
        np.testing.assert_array_equal(rectify_image(image, vision.raw_to_image, (640, 480)), expected)

    def test_edge_and_center_locations_in_mm(self):
        calibration = VisionConfig.load(CONFIG / 'vision.task17.json').calibration
        board = geometry.BoardCoordinates(
            **json.loads((TASK17 / 'board.json').read_text()),
            offset_xy=geometry.read_offsets(TASK17 / 'offset.txt'),
            parallax=geometry.read_parallax(TASK17 / 'parallax.json', [86, 129]),
        )
        local = Localizer(calibration)
        for bbox in [(247, 181, 393, 299), (0, 170, 95, 292), (544, 120, 640, 245), (130, 0, 260, 90)]:
            point = local.localize(bbox, calibration.image_space)
            self.assertIsInstance(point.z, float)
            np.testing.assert_allclose([point.x, point.y], np.array(board.bbox_to_base(bbox)) * 1000)
        with self.assertRaises(LocalizationError):
            local.localize((0, 20, 640, 120), calibration.image_space)

    def test_mismatched_observation_is_rejected(self):
        data = json.loads((CONFIG / 'vision.task17.json').read_text())
        data['observing_joints_deg'][1] = 131
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'bad.json'
            path.write_text(json.dumps(data))
            with self.assertRaises(CalibrationError):
                VisionConfig.load(path)
