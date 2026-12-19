"""Seven-point parallax fit from issue #9; sends no arm commands.

Each block's base-frame position is measured from the board cross in the same
image (cross pixel + tape-measured offset), not from the detector.
"""
import json
from pathlib import Path
import tempfile
import unittest

from dofbot_garbage_yolov5.det_utils import Detection
from dofbot_garbage_yolov5.garbage_identify import GarbageIdentify
from dofbot_garbage_yolov5.geometry import BoardCoordinates, read_parallax

CONFIG = Path(__file__).resolve().parents[1] / "config"


def board_point(u, v):
    return BoardCoordinates().pixel_to_base((u, v))


def measured(cross_px, forward_m, right_m):
    x, y = board_point(*cross_px)
    return x + right_m, y + forward_m


# Median bbox over 10 frames at observation [86, 129]; cross pixel; tape offset from the cross.
FIT_POINTS = {
    "near_centre": ((284.1, 291.1, 433.7, 408.8), measured((345, 261), -0.05, 0)),
    "centre": ((229.2, 91.7, 380.8, 212.0), measured((310, 255), 0, 0)),
    "far_centre": ((234, 0, 386, 58), measured((318, 249), 0.04, 0)),
    "far_left": ((0, 8.7, 122.7, 119.8), measured((308, 254), 0.03, -0.05)),
    "far_right": ((460.2, 6.2, 601.9, 115.6), measured((308, 254), 0.03, 0.05)),
    "near_right": ((481.5, 288.2, 624.4, 406.2), measured((308, 254), -0.05, 0.05)),
    "near_left": ((1.4, 281.3, 137.1, 400.7), measured((308, 255), -0.05, -0.05)),
}


BLOCK_HALF_M = 0.0145


def contact_centre(corner_px, outward):
    """Block centre from its bottom corner nearest the cross and the camera.

    That corner lies on the board, so the rectification maps it without parallax;
    the block is square to the board edges. `outward` is -1 on the left, +1 on the right.
    """
    x, y = board_point(*corner_px)
    return x + outward * BLOCK_HALF_M, y + BLOCK_HALF_M


# 2026-12-10, observation [86, 129]: blocks against the side edges, cut by the image edge.
# Median bbox over 10 frames; truth from the visible contact corner, not the tape.
EDGE_POINTS = {
    "mid_left_edge": ((0.0, 93.2, 72.9, 213.3), contact_centre((104, 288), -1)),
    "mid_right_edge": ((556.1, 82.3, 639.7, 200.8), contact_centre((533, 283), 1)),
}


class FakeDetector:
    def __init__(self, detections):
        self.detections = detections

    def detect(self, image):
        return self.detections


class ParallaxTests(unittest.TestCase):
    def setUp(self):
        self.parallax = read_parallax(CONFIG / "parallax.json", [86, 129])

    def test_corrected_block_positions_match_the_seven_measured_points(self):
        coordinates = BoardCoordinates(parallax=self.parallax)
        for name, (bbox, truth) in FIT_POINTS.items():
            with self.subTest(name):
                x, y = coordinates.bbox_to_base(bbox)
                self.assertLessEqual(abs(x - truth[0]), 0.004, (x, truth))
                self.assertLessEqual(abs(y - truth[1]), 0.004, (y, truth))

    def test_blocks_against_the_side_edges_are_not_pulled_towards_the_centre(self):
        # Without the edge term both blocks land 3.5-3.8 mm too near the centre line.
        # The contact corner is read to about +-0.5 mm, so 1.5 mm separates the two.
        coordinates = BoardCoordinates(parallax=self.parallax)
        for name, (bbox, truth) in EDGE_POINTS.items():
            with self.subTest(name):
                x, y = coordinates.bbox_to_base(bbox)
                self.assertLessEqual(abs(x - truth[0]), 0.0015, (x, truth))
                self.assertLessEqual(abs(y - truth[1]), 0.004, (y, truth))

    def test_edge_term_leaves_the_fitted_interior_unchanged(self):
        x, y = self.parallax.correct(0.04, 0.30)
        cx, cy = self.parallax.center_m
        self.assertAlmostEqual(x, cx + (0.04 - cx) / self.parallax.scale)
        self.assertAlmostEqual(y, cy + (0.30 - cy) / self.parallax.scale)

    def test_uncorrected_far_targets_were_four_centimetres_too_far(self):
        bbox, truth = FIT_POINTS["far_centre"]
        _, y = BoardCoordinates().bbox_to_base(bbox)
        self.assertGreater(y - truth[1], 0.03)

    def test_offset_is_added_after_the_correction(self):
        bbox, _ = FIT_POINTS["centre"]
        plain = BoardCoordinates(parallax=self.parallax).bbox_to_base(bbox)
        shifted = BoardCoordinates(parallax=self.parallax, offset_xy=(0.0066, 0.004)).bbox_to_base(bbox)
        self.assertAlmostEqual(shifted[0] - plain[0], 0.0066)
        self.assertAlmostEqual(shifted[1] - plain[1], 0.004)

    def test_box_cut_by_the_image_edge_uses_its_intact_side(self):
        width, height = self.parallax.top_face_px
        u, v = self.parallax.top_face_center((0, 0, 120, 100))
        self.assertAlmostEqual(u, 120 - width / 2)
        self.assertAlmostEqual(v, 100 - height / 2)

    def test_box_cut_on_both_sides_is_skipped_and_cannot_be_grasped(self):
        coordinates = BoardCoordinates(parallax=self.parallax)
        with self.assertRaisesRegex(ValueError, "both sides"):
            coordinates.bbox_to_base((0, 100, 640, 200))
        cut = Detection("green", (0, 100, 640, 200), 0.99)
        whole = Detection("green", FIT_POINTS["centre"][0], 0.9)
        identifier = GarbageIdentify(FakeDetector([cut, whole]), coordinates)
        positions = identifier.garbage_run(None)
        self.assertEqual(positions["green"], coordinates.bbox_to_base(whole.bbox_px))

    def test_parallax_fitted_at_another_observation_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "refit"):
            read_parallax(CONFIG / "parallax.json", [86, 133])

    def test_incomplete_parallax_configuration_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "parallax.json"
            path.write_text(json.dumps({"observation_xy": [86, 129], "scale": 1.22}))
            with self.assertRaisesRegex(ValueError, "Invalid parallax"):
                read_parallax(path, [86, 129])


if __name__ == "__main__":
    unittest.main()
