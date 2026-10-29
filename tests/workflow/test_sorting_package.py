"""Guard generated ROS output at the Git source boundary."""

from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[2]


class SortingPackageTests(unittest.TestCase):
    def test_generated_ros_outputs_are_ignored_and_not_tracked(self):
        paths = subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines()
        generated = [path for path in paths if any(
            marker in Path(path).parts for marker in ("build", "install", "log")
        )]
        self.assertEqual(generated, [])
        for marker in ("build", "install", "log"):
            path = f"remote-robotic-arm/RobotArm/ros2_dofbot_ws/{marker}/sorting-generated"
            self.assertEqual(subprocess.run(
                ["git", "check-ignore", "-q", path], cwd=ROOT,
            ).returncode, 0)
