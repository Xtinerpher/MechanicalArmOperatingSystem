"""Expose package backend tests to the repository's existing unittest command."""

from pathlib import Path
import sys
import unittest


def load_tests(loader, tests, pattern):
    package = Path(__file__).resolve().parents[1] / "remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting"
    sys.path.insert(0, str(package))
    sys.path.insert(0, str(package / "test"))
    # Nested discovery must not change the outer loader's search directory on Python 3.10.
    package_loader = unittest.TestLoader()
    package_loader.testNamePatterns = loader.testNamePatterns
    return package_loader.discover(str(package / "test"), pattern="test_backend_*.py", top_level_dir=str(package / "test"))
