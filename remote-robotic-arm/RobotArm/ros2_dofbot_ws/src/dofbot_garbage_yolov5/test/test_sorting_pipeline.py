import unittest

import numpy as np

from dofbot_garbage_yolov5.garbage_grap import GarbageGraspMove
from dofbot_garbage_yolov5.geometry import BoardCoordinates
from dofbot_garbage_yolov5.npu_utils import AtlasDetector


class FakeInferenceSession:
    def __init__(self, output):
        self.output = output
        self.input_dtype = None

    def infer(self, inputs):
        self.input_dtype = inputs[0].dtype
        self.input_shape = inputs[0].shape
        return [self.output]


class FakeKinematics:
    def __init__(self):
        self.target = None
        self.joints = [80, 120, 30, 20, 90]

    def solve(self, x, y):
        self.target = (x, y)
        return self.joints


class FakeArm:
    def __init__(self):
        self.commands = []
        self.readings = []
        self.read_ids = []
        self.events = []

    def read_servo(self, index):
        self.read_ids.append(index)
        self.events.append(("read_servo", index))
        return self.readings[index - 1]

    def move_joints(self, joints, duration_ms):
        self.commands.append((list(joints), duration_ms))


class VerifyingArm(FakeArm):
    def __init__(self, verification):
        super().__init__()
        self.verification = iter(verification)

    def verify_joints(self, joints):
        return next(self.verification)


class RecordingVerifyingArm(FakeArm):
    def __init__(self):
        super().__init__()
        self.verified = []

    def verify_joints(self, joints):
        self.verified.append(list(joints))
        return True


class SortingPipelineTests(unittest.TestCase):
    def test_timings_split_motion_wait_from_readback_only_when_enabled(self):
        arm = RecordingVerifyingArm()
        sorter = GarbageGraspMove(
            arm, FakeKinematics(), {"blue": [110, 70, 90, 20, 90]},
            observe_joints=[87, 132, 0, 0, 90], wait=lambda _: None,
        )
        sorter.sort("blue", 0.025, 0.31)
        self.assertIsNone(sorter.timings)

        sorter.timings = {}
        sorter.sort("blue", 0.025, 0.31)
        self.assertEqual(set(sorter.timings), {"motion_wait", "readback"})

    def test_only_grasp_and_drop_critical_moves_are_read_back(self):
        arm = RecordingVerifyingArm()
        sorter = GarbageGraspMove(
            arm, FakeKinematics(), {"blue": [110, 70, 90, 20, 90]},
            observe_joints=[87, 132, 0, 0, 90], open_angle=20,
            close_angle=133, wait=lambda _: None,
        )

        sorter.sort("blue", 0.025, 0.31)

        self.assertEqual(len(arm.commands), 11)
        self.assertEqual(arm.verified, [
            [80, 120, 30, 20, 90, 20],
            [80, 120, 30, 20, 90, 133],
            [110, 70, 90, 20, 90, 133],
            [87, 132, 0, 0, 90, 20],
        ])

    def test_motion_retries_once_then_stops_after_failed_readback(self):
        arm = VerifyingArm([False, False])
        sorter = GarbageGraspMove(
            arm, FakeKinematics(), {"blue": [110, 70, 90, 20, 90]},
            observe_joints=[87, 132, 0, 0, 90], wait=lambda _: None,
        )

        with self.assertRaisesRegex(RuntimeError, "did not reach target"):
            sorter.sort("blue", 0.025, 0.31)
        self.assertEqual(len(arm.commands), 4)
    def test_atlas_detection_returns_original_image_coordinates_and_color(self):
        output = np.zeros((1, 25200, 9), dtype=np.float16)
        output[0, 0] = [320, 320, 100, 100, 0.9, 0.02, 0.02, 0.94, 0.02]
        output[0, 1] = [322, 322, 98, 98, 0.8, 0.02, 0.02, 0.94, 0.02]
        output[0, 2] = [320, 320, 100, 100, 0.9, 0.94, 0.02, 0.02, 0.02]
        detector = AtlasDetector(session=FakeInferenceSession(output))

        detections = detector.detect(np.zeros((480, 640, 3), dtype=np.uint8))

        self.assertEqual([item.color for item in detections], ["red", "blue"])
        self.assertEqual(detections[0].bbox_px, (270.0, 190.0, 370.0, 290.0))
        self.assertAlmostEqual(detections[1].confidence, 0.846, places=3)
        self.assertEqual(detector.session.input_shape, (1, 3, 640, 640))
        self.assertEqual(detector.session.input_dtype, np.dtype(np.float16))

    def test_board_coordinates_use_measured_square_and_near_edge_distance(self):
        coordinates = BoardCoordinates()

        self.assertEqual(coordinates.pixel_to_base((320, 480)), (0.0, 0.2))
        self.assertEqual(coordinates.pixel_to_base((0, 0)), (-0.08, 0.36))
        self.assertEqual(coordinates.pixel_to_base((640, 480)), (0.08, 0.2))

    def test_measured_pick_pixel_uses_observed_horizontal_axis_direction(self):
        coordinates = BoardCoordinates(offset_xy=(0.016, 0.01))

        target = coordinates.pixel_to_base((150.375, 293.0))

        np.testing.assert_allclose(target, (-0.02640625, 0.2723333333))

    def test_board_coordinates_reject_pixels_outside_the_calibrated_frame(self):
        with self.assertRaises(ValueError):
            BoardCoordinates().pixel_to_base((641, 240))

    def test_color_sort_uses_one_inverse_solution_and_the_taught_bin_pose(self):
        arm = FakeArm()
        kinematics = FakeKinematics()
        sorter = GarbageGraspMove(
            arm, kinematics, {"blue": [110, 70, 90, 20, 90]},
            observe_joints=[87, 132, 0, 0, 90], open_angle=20,
            close_angle=133, wait=lambda _: None,
        )

        sorter.sort("blue", 0.025, 0.31)

        self.assertEqual(kinematics.target, (0.025, 0.31))
        self.assertEqual([command[0] for command in arm.commands], [
            [87, 80, 60, 50, 90, 20],
            [80, 80, 60, 50, 90, 20],
            [80, 120, 30, 20, 90, 20],
            [80, 120, 30, 20, 90, 133],
            [80, 80, 60, 50, 90, 133],
            [110, 80, 60, 50, 90, 133],
            [110, 70, 90, 20, 90, 133],
            [110, 70, 90, 20, 90, 20],
            [110, 80, 60, 50, 90, 20],
            [87, 80, 60, 50, 90, 20],
            [87, 132, 0, 0, 90, 20],
        ])

    def test_unreachable_block_does_not_hide_a_reachable_block_of_the_same_color(self):
        from dofbot_garbage_yolov5.garbage_identify import GarbageIdentify

        class BoardKinematics(FakeKinematics):
            def solve(self, x, y):
                if y > 0.3:
                    raise ValueError("No usable IK solution")
                return super().solve(x, y)

        output = np.zeros((1, 25200, 9), dtype=np.float16)
        output[0, 0] = [320, 120, 40, 40, 0.95, 0.02, 0.02, 0.94, 0.02]
        output[0, 1] = [480, 480, 40, 40, 0.8, 0.02, 0.02, 0.94, 0.02]
        detector = AtlasDetector(session=FakeInferenceSession(output))
        kinematics, arm = BoardKinematics(), FakeArm()
        sorter = GarbageGraspMove(
            arm, kinematics, {"blue": [110, 70, 90, 20, 90]},
            observe_joints=[87, 132, 0, 0, 90], wait=lambda _: None,
        )
        identifier = GarbageIdentify(detector, BoardCoordinates(), kinematics, sorter)
        identifier.garbage_run(np.zeros((480, 640, 3), np.uint8))

        self.assertTrue(identifier.grasp_one())

        np.testing.assert_allclose(kinematics.target, (0.04, 0.2266666667))
        self.assertEqual(len(arm.commands), 11)
        self.assertEqual(arm.commands[-1][0], [87, 132, 0, 0, 90, 20])

    def test_requested_color_is_grasped_even_when_another_block_is_more_confident(self):
        from dofbot_garbage_yolov5.garbage_identify import GarbageIdentify

        output = np.zeros((1, 25200, 9), dtype=np.float16)
        output[0, 0] = [320, 120, 40, 40, 0.95, 0.94, 0.02, 0.02, 0.02]   # red, more confident
        output[0, 1] = [480, 480, 40, 40, 0.8, 0.02, 0.02, 0.94, 0.02]    # blue
        detector = AtlasDetector(session=FakeInferenceSession(output))
        kinematics, arm = FakeKinematics(), FakeArm()
        sorter = GarbageGraspMove(
            arm, kinematics, {"red": [50, 20, 62, 43, 90], "blue": [110, 70, 90, 20, 90]},
            observe_joints=[87, 132, 0, 0, 90], wait=lambda _: None,
        )
        identifier = GarbageIdentify(detector, BoardCoordinates(), kinematics, sorter)
        identifier.garbage_run(np.zeros((480, 640, 3), np.uint8))

        self.assertEqual(identifier.grasp_one(colors=["blue"]), "blue")

        np.testing.assert_allclose(kinematics.target, (0.04, 0.2266666667))
        drop = [command for command, _ in arm.commands if command[:5] == [110, 70, 90, 20, 90]]
        self.assertTrue(drop)

    def test_several_colours_are_grasped_nearest_first_and_others_left(self):
        from dofbot_garbage_yolov5.garbage_identify import GarbageIdentify

        output = np.zeros((1, 25200, 9), dtype=np.float16)
        output[0, 0] = [320, 120, 40, 40, 0.95, 0.94, 0.02, 0.02, 0.02]   # red, far, most confident
        output[0, 1] = [480, 480, 40, 40, 0.8, 0.02, 0.02, 0.94, 0.02]    # blue, near
        output[0, 2] = [160, 300, 40, 40, 0.9, 0.02, 0.94, 0.02, 0.02]    # green, middle, not listed
        detector = AtlasDetector(session=FakeInferenceSession(output))
        kinematics, arm = FakeKinematics(), FakeArm()
        sorter = GarbageGraspMove(
            arm, kinematics, {"red": [50, 20, 62, 43, 90], "blue": [110, 70, 90, 20, 90]},
            observe_joints=[87, 132, 0, 0, 90], wait=lambda _: None,
        )
        identifier = GarbageIdentify(detector, BoardCoordinates(), kinematics, sorter)
        identifier.garbage_run(np.zeros((480, 640, 3), np.uint8))

        self.assertEqual(identifier.grasp_one(colors=["red", "blue"]), "blue")
        np.testing.assert_allclose(kinematics.target, (0.04, 0.2266666667))   # blue first

        arm.commands.clear()
        self.assertIsNone(identifier.grasp_one(colors=["yellow"]))
        self.assertEqual(arm.commands, [])

    def test_requested_color_absent_never_moves_the_arm(self):
        from dofbot_garbage_yolov5.garbage_identify import GarbageIdentify

        output = np.zeros((1, 25200, 9), dtype=np.float16)
        output[0, 0] = [320, 240, 40, 40, 0.95, 0.94, 0.02, 0.02, 0.02]   # red only
        detector = AtlasDetector(session=FakeInferenceSession(output))
        arm = FakeArm()
        sorter = GarbageGraspMove(
            arm, FakeKinematics(), {"red": [50, 20, 62, 43, 90], "green": [137, 38, 45, 19, 90]},
            observe_joints=[87, 132, 0, 0, 90], wait=lambda _: None,
        )
        identifier = GarbageIdentify(detector, BoardCoordinates(), FakeKinematics(), sorter)
        identifier.garbage_run(np.zeros((480, 640, 3), np.uint8))

        self.assertIsNone(identifier.grasp_one(colors=["green"]))
        self.assertEqual(arm.commands, [])

    def test_unknown_color_never_moves_the_arm(self):
        arm = FakeArm()
        sorter = GarbageGraspMove(
            arm, FakeKinematics(), {}, observe_joints=[87, 132, 0, 0, 90],
            open_angle=20, close_angle=133, wait=lambda _: None,
        )

        with self.assertRaises(ValueError):
            sorter.sort("purple", 0.0, 0.28)
        self.assertEqual(arm.commands, [])

    def test_detection_scales_back_to_a_smaller_camera_frame(self):
        output = np.zeros((1, 25200, 9), dtype=np.float16)
        output[0, 0] = [320, 320, 200, 100, 0.9, 0.94, 0.02, 0.02, 0.02]
        detector = AtlasDetector(session=FakeInferenceSession(output))
        detections = detector.detect(np.zeros((240, 320, 3), dtype=np.uint8))
        self.assertEqual(detections[0].bbox_px, (110.0, 95.0, 210.0, 145.0))

    def test_no_detections_produces_no_target_coordinates(self):
        from dofbot_garbage_yolov5.garbage_identify import GarbageIdentify
        detector = AtlasDetector(session=FakeInferenceSession(
            np.zeros((1, 25200, 9), dtype=np.float16)
        ))
        identifier = GarbageIdentify(detector, BoardCoordinates())
        self.assertEqual(identifier.garbage_run(np.zeros((480, 640, 3), np.uint8)), {})

    def test_nonfinite_model_output_is_rejected(self):
        output = np.zeros((1, 25200, 9), dtype=np.float16)
        output[0, 0, 4] = np.nan
        detector = AtlasDetector(session=FakeInferenceSession(output))
        with self.assertRaises(ValueError):
            detector.detect(np.zeros((480, 640, 3), np.uint8))

    def test_one_frame_selects_the_most_confident_block_of_each_color(self):
        from dofbot_garbage_yolov5.garbage_identify import GarbageIdentify
        output = np.zeros((1, 25200, 9), dtype=np.float16)
        output[0, 0] = [160, 320, 40, 40, 0.6, 0.02, 0.02, 0.94, 0.02]
        output[0, 1] = [480, 320, 40, 40, 0.9, 0.02, 0.02, 0.94, 0.02]
        detector = AtlasDetector(session=FakeInferenceSession(output))
        identifier = GarbageIdentify(detector, BoardCoordinates())
        positions = identifier.garbage_run(np.zeros((480, 640, 3), np.uint8))
        self.assertEqual(set(positions), {"blue"})
        np.testing.assert_allclose(positions["blue"], (0.04, 0.28))

    def test_measured_board_center_and_offsets_are_in_metres(self):
        point = BoardCoordinates(offset_xy=(0.016, 0.01)).pixel_to_base((320, 240))
        np.testing.assert_allclose(point, (0.016, 0.29))

    def test_unordered_calibration_corners_warp_the_image_to_640_by_480(self):
        from dofbot_garbage_yolov5.geometry import Perspective_transform
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        image[10, 10] = [0, 0, 255]
        image[470, 10] = [0, 255, 0]
        corners = [[630, 470], [10, 10], [630, 10], [10, 470]]
        warped = Perspective_transform(corners, image)
        self.assertEqual(warped.shape, (480, 640, 3))
        np.testing.assert_array_equal(warped[0, 0], [0, 0, 255])

    def test_invalid_calibration_cannot_be_used_to_localize_a_target(self):
        from dofbot_garbage_yolov5.geometry import Perspective_transform
        with self.assertRaises(ValueError):
            Perspective_transform([[0, 0]] * 4, np.zeros((480, 640, 3), np.uint8))

    def test_out_of_range_or_nonfinite_inverse_solutions_never_move_the_arm(self):
        for solution in ([80, -1, 30, 20, 90], [80, 120, np.nan, 20, 90],
                         [80, 120, 30, 20, 271], [80, 120, 30, 20]):
            with self.subTest(solution=solution):
                arm = FakeArm()
                kinematics = FakeKinematics()
                kinematics.joints = solution
                sorter = GarbageGraspMove(
                    arm, kinematics, {"blue": [110, 70, 90, 20, 90]},
                    observe_joints=[87, 132, 0, 0, 90], wait=lambda _: None,
                )
                with self.assertRaises(ValueError):
                    sorter.sort("blue", 0.025, 0.31)
                self.assertEqual(arm.commands, [])

    def test_taught_joint_five_can_use_its_full_270_degree_range(self):
        arm = FakeArm()
        sorter = GarbageGraspMove(
            arm, FakeKinematics(), {"blue": [110, 70, 90, 20, 265]},
            observe_joints=[87, 132, 0, 0, 90], wait=lambda _: None,
        )
        sorter.sort("blue", 0.025, 0.31)
        self.assertIn([110, 70, 90, 20, 265, 20], [row[0] for row in arm.commands])

    def test_bin_recording_only_prompts_and_reads_five_arm_joints(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from dofbot_garbage_yolov5.garbage_grap import record_bin_pose
        with TemporaryDirectory(dir=Path(__file__).parent) as temporary:
            path = Path(temporary) / "bin_poses.json"
            arm = FakeArm()
            arm.readings = [105, 70, 35, 45, 90, 20]
            prompts = []

            record_bin_pose(arm, "red", path, confirm=prompts.append)

            self.assertEqual(arm.read_ids, [1, 2, 3, 4, 5])
            self.assertEqual(arm.events, [*( ("read_servo", index) for index in range(1, 6) )])
            self.assertEqual(json.loads(path.read_text()), {"red": [105, 70, 35, 45, 90]})
            self.assertEqual(arm.commands, [])
            self.assertIn("red", prompts[0])
            self.assertNotIn("扭矩", prompts[0])

    def test_bin_recording_reads_angles_without_issuing_motion(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from dofbot_garbage_yolov5.garbage_grap import record_bin_pose
        with TemporaryDirectory(dir=Path(__file__).parent) as temporary:
            path = Path(temporary) / "bin_poses.json"
            path.write_text('{"red": [100, 60, 30, 20, 90]}')
            arm = FakeArm()
            arm.readings = [110, 70, 90, 20, 265]
            record_bin_pose(arm, "blue", path, confirm=lambda _: None)
            self.assertEqual(json.loads(path.read_text()), {
                "red": [100, 60, 30, 20, 90], "blue": [110, 70, 90, 20, 265],
            })
            self.assertEqual(arm.commands, [])

    def test_manual_bin_recording_needs_no_arm_connection(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from dofbot_garbage_yolov5.garbage_grap import record_bin_pose
        with TemporaryDirectory(dir=Path(__file__).parent) as temporary:
            path = Path(temporary) / "bin_poses.json"
            path.write_text('{"red": [100, 60, 30, 20, 90]}')
            record_bin_pose(None, "yellow", path, joints=[45, 65, 80, 25, 90])
            self.assertEqual(json.loads(path.read_text()), {
                "red": [100, 60, 30, 20, 90], "yellow": [45, 65, 80, 25, 90],
            })

    def test_failed_joint_read_preserves_the_existing_bin_file(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from dofbot_garbage_yolov5.garbage_grap import record_bin_pose
        with TemporaryDirectory(dir=Path(__file__).parent) as temporary:
            path = Path(temporary) / "bin_poses.json"
            original = '{"red": [100, 60, 30, 20, 90]}'
            path.write_text(original)
            arm = FakeArm()
            arm.readings = [110, None, 90, 20, 90]
            with self.assertRaises(RuntimeError):
                record_bin_pose(arm, "blue", path, confirm=lambda _: None)
            self.assertEqual(path.read_text(), original)
            self.assertEqual(arm.read_ids, [1, 2, 3, 4, 5])
            self.assertEqual(arm.commands, [])


if __name__ == "__main__":
    unittest.main()
