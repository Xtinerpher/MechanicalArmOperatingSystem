import unittest

from dofbot_garbage_yolov5.sort_session import ColorSortSession


class ColorSortSessionTests(unittest.TestCase):
    def test_budget_is_at_least_three_and_twice_the_colour_count(self):
        self.assertEqual(ColorSortSession(["red"]).budget, 3)
        self.assertEqual(ColorSortSession(["red", "blue"]).budget, 4)
        self.assertEqual(ColorSortSession(["red", "blue", "green", "yellow"]).budget, 8)

    def test_grasped_colour_gone_from_next_frame_is_a_success(self):
        session = ColorSortSession(["red", "blue"])
        session.see({"red", "blue"})
        session.record("blue")
        session.see({"red"})
        self.assertEqual(session.succeeded, ["blue"])
        self.assertEqual(session.remaining, ["red"])
        self.assertFalse(session.finished)

    def test_colour_still_on_board_stays_wanted_and_is_retried(self):
        session = ColorSortSession(["red"])
        session.see({"red"})
        session.record("red")
        session.see({"red"})
        self.assertEqual(session.remaining, ["red"])
        self.assertTrue(session.visible)
        self.assertFalse(session.finished)

    def test_run_ends_when_every_colour_succeeds(self):
        session = ColorSortSession(["red"])
        session.see({"red"})
        session.record("red")
        session.see(set())
        self.assertTrue(session.finished)
        self.assertIn("成功: red", session.summary())
        self.assertIn("失败: 无", session.summary())

    def test_run_ends_when_the_attempt_budget_is_spent(self):
        session = ColorSortSession(["red"])
        for _ in range(3):
            session.see({"red"})
            session.record("red")
        session.see({"red"})
        self.assertTrue(session.finished)
        self.assertEqual(session.attempts, 3)
        self.assertIn("失败: red（抓取后仍在板上）", session.summary())

    def test_run_ends_after_ten_frames_without_a_wanted_colour(self):
        session = ColorSortSession(["red"])
        for _ in range(9):
            session.see({"green"})
        self.assertFalse(session.finished)
        session.see({"green"})
        self.assertTrue(session.finished)
        self.assertIn("失败: red（连续 10 帧未检测到待抓颜色）", session.summary())

    def test_seeing_a_wanted_colour_resets_the_missing_count(self):
        session = ColorSortSession(["red"])
        for _ in range(9):
            session.see(set())
        session.see({"red"})
        for _ in range(9):
            session.see(set())
        self.assertFalse(session.finished)

    def test_run_ends_when_visible_colours_cannot_be_grasped(self):
        session = ColorSortSession(["red", "blue"])
        session.see({"red", "blue"})
        session.cannot_grasp()
        self.assertTrue(session.finished)
        self.assertIn("无逆解", session.summary())
        self.assertIn("成功: 无", session.summary())


if __name__ == "__main__":
    unittest.main()
