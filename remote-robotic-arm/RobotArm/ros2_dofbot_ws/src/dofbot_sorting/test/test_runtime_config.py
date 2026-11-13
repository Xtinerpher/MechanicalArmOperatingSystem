"""Profiles must not promote historical or synthetic values to real motion."""

from dataclasses import asdict
from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dofbot_sorting.motion import MotionConfig
from dofbot_sorting.runtime_config import load_motion, match_profiles


class RuntimeConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "motion.json"
        self.motion = MotionConfig(
            (90,) * 5,
            {b: (90,) * 5 for b in ("harmful", "kitchen", "recyclable", "other")},
            ((0, 180),) * 5,
            1,
            20,
            133,
            (0, 0, 0),
            (-160, 160, 0, 240),
            30,
            1,
        )
        self.data = {"kind": "synthetic", "motion": asdict(self.motion)}

    def save(self):
        self.path.write_text(json.dumps(self.data))

    def test_synthetic_only_permits_dry_run(self):
        self.save()
        loaded, digest, _ = load_motion(self.path)
        self.assertEqual(loaded, self.motion)
        self.assertEqual(len(digest), 64)
        with self.assertRaises(ValueError):
            load_motion(self.path, real=True)

    def test_history_is_never_a_runtime_profile(self):
        self.data["kind"] = "source_snapshot"
        self.save()
        with self.assertRaises(ValueError):
            load_motion(self.path)

    def test_real_requires_measured_verified_and_all_bin_poses(self):
        self.data["kind"] = "measured"
        self.save()
        with self.assertRaises(ValueError):
            load_motion(self.path, real=True)
        self.data["verified"] = True
        self.save()
        self.assertEqual(load_motion(self.path, real=True)[0], self.motion)
        self.data["motion"]["bin_joints_deg"].pop("other")
        self.save()
        with self.assertRaises(ValueError):
            load_motion(self.path, real=True)

    def test_profiles_must_pin_same_vision_bytes_plane_and_observation(self):
        try:
            from dofbot_sorting.vision_config import VisionConfig
        except ImportError:
            self.skipTest("requires vision dependencies")
        vision = VisionConfig.load(
            Path(__file__).resolve().parents[1] / "config/vision.synthetic.json"
        )
        profile = {"vision_config_sha256": vision.sha256}
        match_profiles(vision, self.motion, profile)
        with self.assertRaises(ValueError):
            match_profiles(vision, self.motion, {"vision_config_sha256": "f" * 64})
        different = MotionConfig(**{**asdict(self.motion), "plane_z_mm": 31})
        with self.assertRaises(ValueError):
            match_profiles(vision, different, profile)


if __name__ == "__main__":
    unittest.main()
