import json
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from dofbot_garbage_yolov5 import main as app
from dofbot_garbage_yolov5.garbage_grap import COLORS, GarbageGraspMove


class ObservationStartupTests(unittest.TestCase):
    def test_sort_preserves_the_preview_view_when_already_at_observation(self):
        scene = SimpleNamespace(moved=False)
        arm = MagicMock()
        arm.read_servo.side_effect = lambda index: [88, 130, 1, 1, 90, 19][index - 1]
        arm.move_joints.side_effect = lambda *args: setattr(scene, "moved", True)
        camera = MagicMock()
        camera.read.side_effect = lambda: (
            True, np.full((480, 640, 3), int(scene.moved), dtype=np.uint8)
        )

        open_camera = MagicMock(return_value=camera)

        def detect(frame):
            # Captured repro: homing shifted a stationary block's center up 15.25 px.
            center = (111.5, 236.5) if frame[0, 0, 0] == 0 else (109.0, 221.25)
            return [SimpleNamespace(color="green", confidence=.96, center=center,
                                    bbox_px=(center[0]-40, center[1]-40,
                                             center[0]+40, center[1]+40))]

        detector = MagicMock(labels=COLORS)
        detector.detect.side_effect = detect
        kinematics = MagicMock()
        kinematics.solve.side_effect = lambda x, y: [97, 30+(y-.29)*1000, 52, 54, 95]

        def sorter(*args, **kwargs):
            return GarbageGraspMove(*args, **kwargs, wait=lambda _: None)

        with TemporaryDirectory() as directory, ExitStack() as stack:
            root = Path(directory)
            config = root / "ros2_dofbot_ws/src/dofbot_garbage_yolov5/config"
            calibration = root / "Camera_Cal/config"
            config.mkdir(parents=True)
            calibration.mkdir(parents=True)
            (config / "board.json").write_text("{}")
            (config / "offset.txt").write_text("0.016\n0.01\n")
            (config / "parallax.json").write_text(json.dumps({
                "observation_xy": [88, 130], "scale": 1.22,
                "center_m": [0.0035, 0.131], "top_face_px": [146, 118],
                "edge_start_m": 0.055, "edge_gain": 0.38,
            }))
            (config / "bin_poses.json").write_text(json.dumps(
                {color: [110, 70, 90, 20, 90] for color in COLORS}
            ))
            (calibration / "XYT_config.txt").write_text("x=88\ny=130\nthresh=138\n")
            np.array([[0, 0], [0, 479], [639, 479], [639, 0]],
                     dtype=np.int32).tofile(calibration / "dp.bin")
            stack.enter_context(patch.dict("sys.modules", {
                "rclpy": MagicMock(), "rclpy.node": MagicMock(),
            }))
            for target, value in (
                ("dofbot_garbage_yolov5.kinematics.KinematicsClient", MagicMock(return_value=kinematics)),
                ("dofbot_garbage_yolov5.arm_adapter.ArmAdapter", MagicMock(return_value=arm)),
                ("dofbot_garbage_yolov5.main.AtlasDetector", MagicMock(return_value=detector)),
                ("dofbot_garbage_yolov5.main.GarbageGraspMove", sorter),
                ("dofbot_garbage_yolov5.main.Perspective_transform", lambda _, frame: frame),
                ("dofbot_garbage_yolov5.main.draw_prediction", lambda frame, *_: frame),
                ("cv2.VideoCapture", open_camera),
            ):
                stack.enter_context(patch(target, value))
            stack.enter_context(redirect_stdout(StringIO()))
            common = ["--headless", "--workspace", str(root)]
            app.main(["--mode", "preview", "--check-ik", "--frames", "10", *common])
            preview = json.loads((root / "artifacts/task17/latest.json").read_text())
            expected_joints = preview["ik"]["green"]["joints"]
            arm.move_joints.assert_not_called()
            app.main(["--mode", "sort", "--frames", "5", *common])
            actual = json.loads((root / "artifacts/task17/latest.json").read_text())
            self.assertEqual(actual["targets_m"], preview["targets_m"])
            # Descend-to-pick is the third command when startup preserves the view.
            pick = arm.move_joints.call_args_list[2].args[0]
            self.assertEqual(pick, expected_joints + [20])

            # Reject the first attempt, move on the second. The camera stays open and
            # only the frames queued during the grasp are dropped.
            open_camera.reset_mock()
            camera.reset_mock()
            arm.move_joints.reset_mock()
            kinematics.solve.reset_mock()
            kinematics.solve.side_effect = [ValueError("Unreachable target"), expected_joints]
            app.main(["--mode", "sort", "--frames", "11", *common])
            self.assertEqual(kinematics.solve.call_count, 2)
            self.assertEqual(open_camera.call_count, 1)
            self.assertEqual(camera.release.call_count, 1)
            self.assertEqual(
                camera.read.call_count, 30 + 11 + app.DISCARD_FRAMES_AFTER_GRASP
            )
            self.assertEqual(arm.move_joints.call_count, 11)

    def test_observation_read_failure_stops_before_motion(self):
        arm = MagicMock()
        arm.read_servo.return_value = None
        sorter = GarbageGraspMove(arm, None, {}, [88, 130, 0, 0, 90], wait=lambda _: None)
        with self.assertRaises(RuntimeError):
            sorter.observe()
        arm.move_joints.assert_not_called()

    def test_other_starting_pose_still_moves_to_observation(self):
        arm = MagicMock()
        arm.read_servo.side_effect = lambda index: [88, 90, 90, 90, 90, 20][index - 1]
        sorter = GarbageGraspMove(arm, None, {}, [88, 130, 0, 0, 90], wait=lambda _: None)
        sorter.observe()
        self.assertEqual(arm.move_joints.call_args_list[-1].args[0], [88, 130, 0, 0, 90, 20])


if __name__ == "__main__":
    unittest.main()
