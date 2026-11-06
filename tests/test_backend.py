"""Expose package backend tests to the repository's existing unittest command."""

from pathlib import Path
import sys


def load_tests(loader, tests, pattern):
    package = Path(__file__).resolve().parents[1] / "remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting"
    sys.path.insert(0, str(package))
    sys.path.insert(0, str(package / "test"))
    return loader.discover(str(package / "test"), pattern="test_backend_*.py", top_level_dir=str(package / "test"))
