from contextlib import nullcontext
from time import monotonic_ns
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import cv2
import numpy as np

from dofbot_sorting.camera_stream import VerifiedCapture, board_focus


def board():
    image = np.full((480, 640, 3), 205, np.uint8)
    image[9:15, :] = 45
    image[:, 617:624] = 45
    image[251:257, 218:377] = 45
    image[190:310, 295:302] = 45
    return cv2.GaussianBlur(image, (5, 5), .75)


class BoardFocusTests(unittest.TestCase):
    def capture(self, image):
        stream = SimpleNamespace(pause=Mock(return_value=nullcontext()), capture_frame=Mock(return_value=image))
        client = Mock()
        config = SimpleNamespace(raw_to_image=np.eye(3), calibration=SimpleNamespace(
            image_size=(640, 480), version='task17-1.1.0-86-129'))
        capture = VerifiedCapture(stream, client, config, 80)
        now = monotonic_ns()
        client.hold.side_effect = lambda **kw: dict(hold_id='h', boot_id=capture.origin, batch_id='b',
            scan_id='s', confirmed_ns=now-1, deadline_ns=now+15_000_000_000, frame_read_ns=kw.get('frame_read_ns'))
        self.evidence = {}
        self.client = client
        return capture('b', 's', now, self.evidence)

    def test_empty_board_and_yellow_covering_cross(self):
        for covered in (False, True):
            image = board()
            if covered:
                image[170:330, 190:390] = (0, 210, 240)
            self.capture(image)
            attempt = self.evidence['attempts'][0]
            self.assertGreaterEqual(attempt['sharpness'], self.evidence['sharpness_min'])
            self.assertEqual('cross_h' in attempt['regions'], not covered)
            self.assertEqual(self.client.hold.call_args.kwargs['operation'], 'verify')

    def test_insufficient_references_even_with_sharp_block_edges(self):
        image = np.full((480, 640, 3), 210, np.uint8)
        image[:48, :90] = board()[:48, :90]
        image[180:340, 220:400:2] = (230, 15, 0)
        self.assertEqual(board_focus(image)[0], 0)
        with self.assertRaisesRegex(ValueError, '参考'):
            self.capture(image)
        self.assertEqual(len(self.evidence['attempts']), 4)
        self.assertEqual(self.client.hold.call_count, 1)

    def test_blur_or_one_sharp_reference_never_passes(self):
        image = cv2.GaussianBlur(board(), (0, 0), 2)
        image[:48, :90] = board()[:48, :90]
        with self.assertRaises(ValueError):
            self.capture(image)
        self.assertEqual(self.client.hold.call_count, 1)
