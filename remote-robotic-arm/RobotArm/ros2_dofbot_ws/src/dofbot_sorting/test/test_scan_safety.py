from types import SimpleNamespace
import unittest
from unittest.mock import patch

from dofbot_sorting.camera_stream import Frame
from dofbot_sorting.scan_safety import ObservationHold


class CaptureEvidenceTests(unittest.TestCase):
    def test_pose_and_exposure_evidence_rejects_old_frames_and_out_of_tolerance_angles(self):
        profile = SimpleNamespace(timestamp_source="soe", exposure_before_ns=2, exposure_after_ns=12,
                                  pose_margin_deg=0.2, max_pose_gap_ns=100, digest="measured-profile")
        pose = (90.0,) * 6
        with patch("dofbot_sorting.scan_safety.boot_id", return_value="boot"), patch(
                "dofbot_sorting.scan_safety.monotonic_ns", return_value=64):
            guard = ObservationHold(profile, pose, 1.0)
            guard.observation = ("observe", {"angles_deg": pose, "start_ns": 10, "end_ns": 20})
            request = SimpleNamespace(batch_id="batch", scan_id="scan", observe_command_id="observe",
                                      deadline_ns=90, stream_id="stream", frame_sequence=1)
            request.hold_id = guard.begin(request)["hold_id"]

            old = Frame("stream", 21, 0x12000, 1, b"", 43, 0)
            request.exposure_start_ns, request.exposure_end_ns = old.exposure(profile)
            with self.assertRaisesRegex(ValueError, "exposure"):
                guard.frame(request)

            frame = Frame("stream", 31, 0x12000, 2, b"", 52, 0)
            request.frame_sequence = frame.sequence
            request.exposure_start_ns, request.exposure_end_ns = frame.exposure(profile)
            with self.assertRaisesRegex(ValueError, "pose margin"):
                guard.verify(request, {"angles_deg": (90.9, *pose[1:]), "start_ns": 52, "end_ns": 63})
            evidence = guard.verify(request, {"angles_deg": pose, "start_ns": 52, "end_ns": 63})
            self.assertEqual((evidence["frame_sequence"], evidence["exposure_start_ns"]), (2, 29))

            wrong_clock = Frame("stream", 31, 0x10000, 2, b"", 52, 0)
            with self.assertRaisesRegex(ValueError, "monotonic"):
                wrong_clock.exposure(profile)
