from contextlib import nullcontext
import struct
import subprocess
import sys
from time import monotonic_ns, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from dofbot_sorting.camera_stream import CameraStream, VerifiedCapture


class CaptureTests(unittest.TestCase):
    def test_single_frame_process_uses_deadline_and_rejects_partial_data(self):
        stream = CameraStream("helper", "/dev/video0", "yuyv", (2, 2))
        frame = struct.pack("=QIII", 0, 0, 0, 8) + bytes(8)
        outputs = (SimpleNamespace(returncode=0, stdout=frame, stderr=b""),
                   SimpleNamespace(returncode=0, stdout=frame[:-1], stderr=b""),
                   subprocess.TimeoutExpired("helper", 2))
        with patch("dofbot_sorting.camera_stream.subprocess.run", side_effect=outputs) as run:
            deadline = monotonic_ns() + 2_000_000_000
            self.assertEqual(stream.capture_frame(deadline).shape, (2, 2, 3))
            with self.assertRaisesRegex(OSError, "complete frame"):
                stream.capture_frame(deadline)
            with self.assertRaisesRegex(TimeoutError, "camera capture timed out"):
                stream.capture_frame(deadline)
            self.assertEqual(run.call_count, 3)
            for call in run.call_args_list:
                self.assertEqual(call.args[0], ["helper", "/dev/video0", "2", "2", "yuyv", "--one-frame"])
                self.assertTrue(0 < call.kwargs["timeout"] <= 2.0)

    def test_blurred_pixels_outside_calibrated_area_do_not_affect_decision(self):
        patterned = np.zeros((48, 64, 3), np.uint8)
        patterned[:, ::2] = 255
        patterned[8:40, 16:48] = 100
        stream = SimpleNamespace(pause=Mock(return_value=nullcontext()),
                                 capture_frame=Mock(return_value=patterned))
        requested_ns = monotonic_ns()
        hold = {"hold_id": "hold", "boot_id": "boot", "batch_id": "batch", "scan_id": "scan",
                "confirmed_ns": requested_ns - 1, "deadline_ns": requested_ns + 15_000_000_000}
        client = SimpleNamespace(hold=Mock(return_value=hold))
        config = SimpleNamespace(raw_to_image=((1, 0, -16), (0, 1, -8), (0, 0, 1)),
                                 calibration=SimpleNamespace(image_size=(32, 32)))
        with patch("dofbot_sorting.camera_stream.boot_id", return_value="boot"):
            capture = VerifiedCapture(stream, client, config, sharpness_min=80)
        evidence = {}
        with self.assertRaisesRegex(ValueError, "all four new frames"):
            capture("batch", "scan", requested_ns, evidence)
        self.assertEqual(stream.capture_frame.call_count, 4)
        self.assertEqual([attempt["sharpness"] for attempt in evidence["attempts"]], [0.0] * 4)
        self.assertEqual([call.kwargs["operation"] for call in client.hold.call_args_list], ["get"])

    def test_preview_process_is_released_and_restarted_around_a_fresh_capture(self):
        producer = """
import struct
import sys
import time

one = "--one-frame" in sys.argv
brightness = 220 if one else 32
frame = struct.pack("=QIII", 0, 0, 1, 8) + bytes([brightness, 128] * 4)
while True:
    sys.stdout.buffer.write(frame)
    sys.stdout.buffer.flush()
    if one:
        break
    time.sleep(0.02)
"""
        stream = CameraStream("helper", "/dev/video0", "yuyv", (2, 2))
        stream.command = [sys.executable, "-u", "-c", producer]

        def wait_for_preview():
            deadline = monotonic_ns() + 4_000_000_000
            while monotonic_ns() < deadline:
                try:
                    return stream.fresh()
                except ValueError:
                    sleep(0.02)
            self.fail("preview process did not publish a new frame")

        stream.start()
        self.addCleanup(stream.close)
        original = wait_for_preview()
        preview_process = stream.process
        deadline = monotonic_ns() + 4_000_000_000
        with stream.pause(deadline):
            self.assertIsNotNone(preview_process.poll())
            self.assertIsNone(stream.process)
            with self.assertRaisesRegex(ValueError, "frame unavailable"):
                stream.fresh()
            captured = stream.capture_frame(deadline)
            self.assertGreater(captured[0, 0, 0], stream.image(original)[0, 0, 0])
        self.assertNotEqual(wait_for_preview().stream_id, original.stream_id)
