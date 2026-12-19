import math
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from dofbot_garbage_yolov5.geometry import read_offsets
from dofbot_garbage_yolov5.kinematics import KinematicsClient

CONFIG = Path(__file__).resolve().parents[1] / "config"
PICK_OFFSET = read_offsets(CONFIG / "offset.txt")
GRASP_TOOL_LENGTHS = (.10, .11, .12)
# Block centres in board coordinates (m). The 16 cm board and a 29 mm block give
# x in [-0.0655, 0.0655] and y in [0.2145, 0.3455]. Vision finds blocks up to about
# 5 cm past the cross (y ~ 0.332 m; 0/10 frames at 5.5 cm): every position up to
# there must be reachable, including the near edge, both side edges and corners.
BOARD_X = (-.0655, -.06, -.04, -.02, 0, .02, .04, .06, .0655)
BOARD_Y = (.2145, .2155, .22, .23, .25, .27, .29, .30, .31, .32, .325, .332)
BOARD_BOUNDARY_POINTS = [(x, y) for y in BOARD_Y for x in BOARD_X]
NEAR_HALF_MAX_Y = .28


class KinematicsClientTests(unittest.TestCase):
    def setUp(self):
        node = MagicMock()
        node.create_client.return_value.wait_for_service.return_value = True
        modules = {
            "dofbot_info.srv": SimpleNamespace(Kinemarics=SimpleNamespace(Request=SimpleNamespace)),
            "rclpy": SimpleNamespace(spin_until_future_complete=MagicMock()),
        }
        self.modules = patch.dict("sys.modules", modules)
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.client = KinematicsClient(node)
        self.future = self.client.client.call_async.return_value
        self.future.done.return_value = True
        self.future.exception.return_value = None
        self.future.result.return_value = SimpleNamespace(
            joint1=98., joint2=45., joint3=38., joint4=41., joint5=97.
        )

    def test_client_uses_plain_ik_with_zero_target_height(self):
        joints = self.client.solve(-.0368125, .251)
        request = self.client.client.call_async.call_args.args[0]
        self.assertEqual(request.kin_name, "ik")
        self.assertEqual((request.tar_x, request.tar_y, request.tar_z), (-.0368125, .251, 0.))
        self.assertEqual(joints, [98., 45., 38., 41., 97.])

    def test_invalid_service_joint_angles_are_rejected(self):
        for value in (float("nan"), float("inf"), -1., 181.):
            with self.subTest(value=value):
                self.future.result.return_value.joint2 = value
                with self.assertRaisesRegex(ValueError, "no usable IK solution"):
                    self.client.solve(-.0368125, .251)


class KinematicsCliTests(unittest.TestCase):
    def test_sort_accepts_a_target_color(self):
        from dofbot_garbage_yolov5.main import parse_args
        self.assertEqual(parse_args(["--mode", "sort", "--color", "green"]).color, ["green"])
        self.assertEqual(
            parse_args(["--mode", "sort", "--color", "red", "blue"]).color, ["red", "blue"])
        self.assertIsNone(parse_args(["--mode", "sort"]).color)

    def test_removed_height_option_is_rejected(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from dofbot_garbage_yolov5.main import parse_args
        with redirect_stderr(StringIO()) as stderr, self.assertRaises(SystemExit):
            parse_args(["--mode", "preview", "--grasp-z-offset-mm", "-5"])
        self.assertIn("unrecognized arguments", stderr.getvalue())


@unittest.skipUnless(os.environ.get("DOFBOT_RUN_ROS_IK_TESTS") == "1", "requires ROS IK service; sends no arm commands")
class KinematicsServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import rclpy
        from dofbot_info.srv import Kinemarics
        from rclpy.node import Node
        cls.rclpy = rclpy
        cls.request_type = Kinemarics.Request
        rclpy.init()
        cls.node = Node("task17_kinematics_regression")
        cls.client = cls.node.create_client(Kinemarics, "trial_service")
        if not cls.client.wait_for_service(timeout_sec=15.):
            cls.node.destroy_node()
            rclpy.shutdown()
            raise RuntimeError("Start dofbot_server first")

    @classmethod
    def tearDownClass(cls):
        cls.node.destroy_node()
        cls.rclpy.shutdown()

    def request(self, **values):
        request = self.request_type()
        for key, value in values.items():
            setattr(request, key, value)
        future = self.client.call_async(request)
        self.rclpy.spin_until_future_complete(self.node, future, timeout_sec=10.)
        self.assertTrue(future.done(), "Kinematics request timed out")
        return future.result()

    def joints(self, response):
        result = [getattr(response, f"joint{i}") for i in range(1, 6)]
        self.assertTrue(all(math.isfinite(value) for value in result), result)
        return result

    def tool_pose(self, joints):
        """FK wrist position and rotation matrix (columns are the wrist axes)."""
        forward = self.request(kin_name="fk", **{f"cur_joint{i+1}": float(angle) for i, angle in enumerate(joints)})
        r, p, y = forward.roll, forward.pitch, forward.yaw
        c, s = math.cos, math.sin
        rotation = (
            (c(y) * c(p), c(y) * s(p) * s(r) - s(y) * c(r), c(y) * s(p) * c(r) + s(y) * s(r)),
            (s(y) * c(p), s(y) * s(p) * s(r) + c(y) * c(r), s(y) * s(p) * c(r) - c(y) * s(r)),
            (-s(p), c(p) * s(r), c(p) * c(r)),
        )
        return (forward.x, forward.y, forward.z), rotation

    def centre_error(self, joints, target, tools=GRASP_TOOL_LENGTHS):
        """Smallest distance from target to a grasp centre on the tool (wrist z) axis."""
        wrist, rotation = self.tool_pose(joints)
        return min(
            math.dist(target, [wrist[i] + tool * rotation[i][2] for i in range(3)])
            for tool in tools
        )

    def board_request(self, x, y):
        """Block centre in board coordinates to the IK request, as the sorter sends it."""
        return x + PICK_OFFSET[0], y + PICK_OFFSET[1]

    def test_ik_places_the_grasp_centre_above_the_target(self):
        joints = self.joints(self.request(kin_name="ik", tar_x=-.0368125, tar_y=.251))
        self.assertLessEqual(self.centre_error(joints, (-.0368125, .251, .020), tools=(.10,)), .003)

    def test_every_detectable_block_position_is_reachable(self):
        client = KinematicsClient(self.node)
        for x, y in BOARD_BOUNDARY_POINTS:
            with self.subTest(x=x, y=y):
                request = self.board_request(x, y)
                joints = client.solve(*request)
                self.assertLessEqual(self.centre_error(joints, (*request, .020)), .003)

    def test_near_half_grasps_at_the_finger_root_away_from_servo_limits(self):
        client = KinematicsClient(self.node)
        for x, y in BOARD_BOUNDARY_POINTS:
            if y > NEAR_HALF_MAX_Y:
                continue
            with self.subTest(x=x, y=y):
                request = self.board_request(x, y)
                joints = client.solve(*request)
                self.assertLessEqual(self.centre_error(joints, (*request, .020), tools=(.10,)), .003)
                for servo in joints[1:4]:
                    self.assertGreaterEqual(min(servo, 180 - servo), 10, joints)

    def test_fingers_stay_square_to_the_board_when_the_base_turns(self):
        client = KinematicsClient(self.node)
        _, straight = self.tool_pose(client.solve(*self.board_request(0, .28)))
        # The finger-closing axis is the wrist axis that lies along board x when straight.
        axis = max(range(2), key=lambda column: abs(straight[0][column]))
        for x, y in ((-.0655, .2145), (.0655, .2145), (-.0655, .28), (.0655, .28),
                     (-.0655, .30), (.0655, .30)):
            with self.subTest(x=x, y=y):
                _, rotation = self.tool_pose(client.solve(*self.board_request(x, y)))
                skew = math.degrees(math.atan2(rotation[1][axis], rotation[0][axis]))
                self.assertLessEqual(abs(math.remainder(skew, 180)), 2.0)

    def test_blocks_at_the_far_edge_stay_unreachable(self):
        client = KinematicsClient(self.node)
        for x in (-.0655, 0, .0655):
            with self.subTest(x=x):
                with self.assertRaisesRegex(ValueError, "no usable IK solution"):
                    client.solve(*self.board_request(x, .3455))

    def test_legacy_low_height_behavior_is_unchanged(self):
        original = self.request(kin_name="ik", tar_x=-.0368125, tar_y=.251)
        ignored = self.request(kin_name="ik", tar_x=-.0368125, tar_y=.251, tar_z=-.015)
        for before, after in zip(self.joints(original), self.joints(ignored)):
            self.assertAlmostEqual(before, after, places=6)

    def test_nonfinite_targets_and_out_of_range_solutions_are_rejected(self):
        for value in (float("nan"), float("inf")):
            with self.subTest(value=value):
                response = self.request(kin_name="ik", tar_x=value, tar_y=.251)
                self.assertTrue(all(math.isnan(getattr(response, f"joint{i}")) for i in range(1, 6)))
        # Beyond the far edge of the board: no configuration within the servo limits.
        client = KinematicsClient(self.node)
        with self.assertRaisesRegex(ValueError, "no usable IK solution"):
            client.solve(-.012, .36)


if __name__ == "__main__":
    unittest.main()
