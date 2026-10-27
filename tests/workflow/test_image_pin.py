import hashlib
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[2] / 'scripts/ci/pin_ros_image.py'
spec = importlib.util.spec_from_file_location('image_pin', path)
image_pin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(image_pin)


class ImagePinTests(unittest.TestCase):
    def resolve(self, platforms, digest=None):
        raw = json.dumps({'manifests': [{'platform': {'os': 'linux', 'architecture': p}} for p in platforms]}).encode()
        token = io.BytesIO(b'{"token":"fixture"}')
        manifest = io.BytesIO(raw)
        expected = 'sha256:' + hashlib.sha256(raw).hexdigest()
        manifest.headers = {'Docker-Content-Digest': digest or expected}
        with patch.object(image_pin.urllib.request, 'urlopen', side_effect=[token, manifest]):
            return image_pin.resolve(), expected

    def test_verified_multi_platform_content_produces_a_digest_pin(self):
        image, digest = self.resolve(['amd64', 'arm64'])
        self.assertEqual(image, 'ros:humble-ros-base-jammy@' + digest)

    def test_corrupt_manifest_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'did not match'):
            self.resolve(['amd64', 'arm64'], 'sha256:' + '0' * 64)

    def test_missing_expected_platform_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'amd64 and arm64'):
            self.resolve(['amd64'])
