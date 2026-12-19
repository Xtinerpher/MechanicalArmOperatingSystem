"""Real scan archives, planar mapping, action strategy and temporary SQLite."""

from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import cv2
    import numpy as np
    import PIL
except ImportError:
    raise unittest.SkipTest("requires vision dependencies and Pillow")

from dofbot_sorting.arm_device import DryRunActuator
from dofbot_sorting.backend_contracts import Control, utc_now
from dofbot_sorting.camera_stream import CameraStream, VerifiedCapture
from dofbot_sorting.control import CoordinatorControl
from dofbot_sorting.coordinator import BatchCoordinator
from dofbot_sorting.contracts import MotionStatus
from dofbot_sorting.images import FileImageStore
from dofbot_sorting.localization import Localizer
from dofbot_sorting.motion import MotionConfig, MotionExecutor, KinematicsSolution
from dofbot_sorting.ros_coordinator import RosTransport
from dofbot_sorting.storage import Queries, Store, initialize_database
from dofbot_sorting.vision import VisionScanner
from dofbot_sorting.vision_config import VisionConfig


class Transport:
    def __init__(self, root):
        self.colors = ["red", "green", "blue", "yellow"]
        self.config = VisionConfig.load(
            Path(__file__).resolve().parents[1] / "config/vision.synthetic.json"
        )
        self.scanner = VisionScanner(
            lambda: np.zeros((480, 640, 3), np.uint8),
            self.infer,
            FileImageStore(root),
            config=self.config,
            model_version="fixture-model",
        )
        config = MotionConfig(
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
        self.actuator = DryRunActuator((90,) * 5, config.gripper_open_deg)
        self.executor = MotionExecutor(self, self.actuator, config)
        self.commands, self.scans = [], []
        self.on_scan = lambda: None
        self.on_motion = lambda command: None
        self.keep = False
        self.early_result = False
        self.outcome = None

    def solve(self, *a, **k):
        return KinematicsSolution(True, (90,) * 5)

    def infer(self, tensor):
        rows = []
        for i, color in enumerate(self.colors):
            row = [100 + i * 100, 200, 20, 20, 0.99, 0, 0, 0, 0]
            row[5 + ["red", "green", "blue", "yellow"].index(color)] = 0.99
            rows.append(row)
        return np.array([rows], dtype=np.float32).reshape(1, -1, 9)

    def scan(self, batch_id, scan_id):
        self.scans.append(scan_id)
        response = self.scanner.scan(batch_id, scan_id)
        self.on_scan()
        return response

    def motion(self, command, *, submitted, feedback, result):
        self.commands.append(command)
        self.on_motion(command)
        if not self.early_result:
            submitted()
        status = self.outcome or self.executor.execute(command, feedback=feedback)
        if status.command_id != command.command_id:
            status = MotionStatus(
                command.command_id, status.state, reason=status.reason
            )
        result(status)
        if self.early_result:
            submitted()
        if command.action == "sort" and status.state == "completed":
            color = {
                "harmful": "red",
                "kitchen": "green",
                "recyclable": "blue",
                "other": "yellow",
            }[command.bin_id]
            if not self.keep and color in self.colors:
                self.colors.remove(color)
        return status


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.database = self.root / "records.sqlite"
        initialize_database(self.database)
        self.store = Store(self.database)
        self.queries = Queries(self.database)
        self.clock = [100.0]

        def probe():
            now = utc_now()
            return {
                "ready": True,
                "checked_at": now,
                "placement_instructions": ["software fixture"],
                "devices": [
                    {"id": d, "ready": True, "checked_at": now, "reason": "fixture"}
                    for d in ("camera", "inference", "arm", "calibration", "storage")
                ],
            }

        self.control = CoordinatorControl(
            self.store, probe=probe, monotonic=lambda: self.clock[0]
        )
        self.control.session("query", "page")
        self.control.session("claim", "page")
        self.transport = Transport(self.root / "images")
        self.coordinator = BatchCoordinator(
            self.control,
            self.transport,
            Localizer(self.transport.config.calibration),
            self.root / "images",
            config_sha256=self.transport.config.sha256,
            model_version="fixture-model",
            adoption_threshold=0.5,
        )

    def start(self, colors=("red",)):
        response = self.control.control(Control("start", "page", "start", colors))
        self.assertTrue(response["accepted"])
        self.batch_id = response["batch_id"]

    def stop(self):
        self.control.control(Control("stop", "page", "stop", batch_id=self.batch_id))

    def test_four_color_batch_uses_new_archives_and_persists_every_command(self):
        self.start(("red", "green", "blue", "yellow"))
        for _ in range(9):
            self.coordinator.step()
        batch = self.queries.batch(self.batch_id)
        self.assertEqual(self.coordinator.fault, "")
        self.assertEqual(batch["state"], "completed")
        self.assertEqual(len(self.transport.scans), 9)
        self.assertEqual(len(set(self.transport.scans)), 9)
        self.assertEqual(
            [c.action for c in self.transport.commands], ["observe", "sort", "observe"] * 4 + ["observe"]
        )
        self.assertEqual(len(self.transport.actuator.commands), 44)
        with self.store.connection() as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT count(*) FROM motions WHERE submission='terminal'"
                ).fetchone()[0],
                13,
            )

    def _run_guarded_scan(self, frames, *, drift=False, timed_out=False, mismatch=False):
        transport = self.transport
        events = []
        with patch("dofbot_sorting.scan_safety.boot_id", return_value="test-boot"):
            transport.executor = MotionExecutor(
                transport, transport.actuator, transport.executor.config, guard_scans=True,
            )
        read_joints = transport.actuator.read_joints

        def read():
            events.append("readback")
            return read_joints()

        transport.actuator.read_joints = read

        def hold(operation, *, timeout_sec, **fields):
            fields.setdefault("hold_id", "")
            request = SimpleNamespace(operation=operation, **fields)
            evidence = transport.executor.scan_hold(request)
            if mismatch and operation == "finish":
                evidence = dict(evidence, pose_check=None)
            return json.loads(json.dumps(evidence))

        def scan(request, *, timeout_sec):
            return transport.scanner.scan(request.batch_id, request.scan_id)

        wire = SimpleNamespace(
            client=SimpleNamespace(hold=hold, scan=scan), real=True, origin="test-boot", scan_timeout=15,
        )
        transport.scan = lambda *a, **kw: RosTransport.scan(wire, *a, **kw)
        stream = CameraStream("helper", "/dev/video0", "mjpg", transport.config.raw_size)
        with patch("dofbot_sorting.camera_stream.boot_id", return_value="test-boot"):
            transport.scanner.verified_capture = VerifiedCapture(stream, wire.client, transport.config, 80)
        original_inference = transport.scanner.inference

        def inference(tensor):
            events.append("inference")
            return original_inference(tensor)

        transport.scanner.inference = inference
        frames = iter(frames)

        def read_frame(command, *, capture_output, timeout):
            self.assertTrue(stream.paused)
            self.assertEqual(command[-1], "--one-frame")
            self.assertGreater(timeout, 0)
            events.append("reopen")
            if timed_out:
                raise subprocess.TimeoutExpired(command, timeout)
            pixels = next(frames)
            if drift:
                transport.actuator.gripper += 2
            encoded, data = cv2.imencode(".jpg", pixels)
            self.assertTrue(encoded)
            return SimpleNamespace(returncode=0, stdout=struct.pack("=QIII", 0, 0, 0, data.size)
                                   + data.tobytes(), stderr=b"")

        self.coordinator.require_capture_proof = True
        self.start(("red", "green"))
        with (
            patch.dict(sys.modules, {"dofbot_info.srv": SimpleNamespace(Scan=SimpleNamespace(Request=SimpleNamespace))}),
            patch("dofbot_sorting.camera_stream.subprocess.run", side_effect=read_frame),
        ):
            self.coordinator.step()
        self.assertFalse(stream.paused)
        with self.store.connection() as conn:
            row = conn.execute("SELECT status, reason, metadata_json FROM scans").fetchone()
        return events, row

    def test_real_scan_reopens_on_blur_and_verifies_pose_before_using_clear_frame(self):
        blurred = np.zeros((480, 640, 3), np.uint8)
        clear = blurred.copy()
        clear[:, ::8] = 255
        events, row = self._run_guarded_scan([blurred, blurred, blurred, clear])
        self.assertEqual(events[:7], ["readback", "reopen", "reopen", "reopen", "reopen", "readback", "inference"])
        self.assertEqual(row["status"], "OK")
        evidence = json.loads(row["metadata_json"])["capture_evidence"]
        self.assertEqual([attempt["number"] for attempt in evidence["attempts"]], [1, 2, 3, 4])
        self.assertLess(evidence["attempts"][2]["sharpness"], evidence["sharpness_min"])
        self.assertGreaterEqual(evidence["attempts"][3]["sharpness"], evidence["sharpness_min"])
        self.assertEqual([command.action for command in self.transport.commands], ["observe", "sort"])

    def test_real_scan_blur_exhaustion_stops_the_batch(self):
        blurred = np.zeros((480, 640, 3), np.uint8)
        events, row = self._run_guarded_scan([blurred] * 4)
        self.assertEqual(events, ["readback"] + ["reopen"] * 4)
        self.assertEqual(row["status"], "CAPTURE_ERROR")
        self.assertIn("too blurred", row["reason"])
        self._assert_no_sort_after_failed_capture()

    def test_real_scan_camera_timeout_stops_the_batch(self):
        events, row = self._run_guarded_scan([], timed_out=True)
        self.assertEqual(events, ["readback", "reopen"])
        self.assertEqual(row["status"], "CAPTURE_ERROR")
        self.assertIn("camera capture timed out", row["reason"])
        self._assert_no_sort_after_failed_capture()

    def test_real_scan_post_capture_pose_mismatch_stops_the_batch(self):
        clear = np.zeros((480, 640, 3), np.uint8)
        clear[:, ::8] = 255
        events, row = self._run_guarded_scan([clear], drift=True)
        self.assertEqual(events, ["readback", "reopen", "readback"])
        self.assertEqual(row["status"], "CAPTURE_ERROR")
        self.assertIn("outside the observation pose tolerance", row["reason"])
        self._assert_no_sort_after_failed_capture()

    def test_real_scan_without_motion_side_evidence_cannot_reach_sort(self):
        clear = np.zeros((480, 640, 3), np.uint8)
        clear[:, ::8] = 255
        events, row = self._run_guarded_scan([clear], mismatch=True)
        self.assertEqual(events, ["readback", "reopen", "readback", "inference"])
        self.assertEqual(row["status"], "IMAGE_SAVE_ERROR")
        self._assert_no_sort_after_failed_capture()

    def _assert_no_sort_after_failed_capture(self):
        self.assertEqual(self.queries.batch(self.batch_id)["state"], "needs_review")
        self.coordinator.step()
        self.assertEqual([command.action for command in self.transport.commands], ["observe"])
        self.assertEqual(self.transport.actuator.commands, [])

    def run_steps(self, count):
        for _ in range(count):
            self.coordinator.step()
            self.assertFalse(self.coordinator.fault)
        return self.queries.current()

    def test_two_new_absences_and_ignore_unrequested_colors(self):
        self.start()
        batch = self.run_steps(2)
        self.assertEqual(batch["targets"][0]["state"], "processing")
        self.assertEqual(batch["attempts"][0]["clear_count"], 1)
        batch = self.run_steps(1)
        self.assertEqual(batch["state"], "completed")
        attempt, = batch["attempts"]
        self.assertEqual(attempt["verification"], "passed")
        self.assertEqual(attempt["before_scan_id"], self.transport.scans[0])
        self.assertEqual(attempt["after_scan_id"], self.transport.scans[2])
        self.assertEqual([d["color"] for d in batch["latest_scan"]["detections"]], ["green", "blue", "yellow"])
        stages = [e["reason"] for e in batch["events"] if e["phase"] == "executing" and e["command_id"]]
        self.assertEqual(stages, ["接近目标", "夹取", "抬升", "转移", "释放", "返回观察位"])

    def test_nearest_retries_without_rotation_and_last_attempt_can_succeed(self):
        self.start(("red", "green"))
        self.transport.colors = ["red", "green"]
        def distances(tensor):
            rows = self.transport.infer(tensor)
            for i, color in enumerate(self.transport.colors):
                rows[0, i, 1] = 340 if color == "red" else 190
            return rows
        self.transport.scanner.inference = distances
        self.transport.keep = True
        self.run_steps(2)
        self.transport.keep = False
        batch = self.run_steps(6)
        self.assertEqual(batch["state"], "completed")
        self.assertEqual(batch["max_attempts"], 4)
        self.assertEqual([a["color"] for a in batch["attempts"]], ["green"] * 3 + ["red"])
        self.assertEqual([a["verification"] for a in batch["attempts"]], ["visible"] * 2 + ["passed"] * 2)
        self.assertEqual(len({a["command_id"] for a in batch["attempts"]}), 4)
        self.assertEqual(len({a["before_scan_id"] for a in batch["attempts"]}), 4)

    def test_budget_exhaustion_waits_for_last_check_and_preserves_machine_result(self):
        self.transport.keep = True
        self.start()
        self.assertEqual(self.run_steps(3)["state"], "running")
        batch = self.run_steps(4)
        self.assertEqual(batch["state"], "needs_review")
        self.assertEqual(len(batch["attempts"]), 3)
        self.assertEqual(len(self.transport.scans), 4)
        self.assertEqual(batch["targets"][0]["state"], "failed")
        self.assertIn("上限", batch["reason"])
        note = "红色：视觉误检或漏检；已检查"
        self.control.control(Control("close", "page", "close_review", batch_id=self.batch_id, review_note=note))
        closed = self.run_steps(1)
        self.assertEqual(closed["state"], "stopped")
        self.assertEqual(closed["attempts"], batch["attempts"])
        self.assertEqual(closed["review_note"], note)
        self.assertEqual(closed["machine_reason"], batch["reason"])

    def test_missing_three_frames_does_not_prove_success(self):
        self.transport.colors = []
        self.start()
        self.assertEqual(self.run_steps(2)["state"], "running")
        batch = self.run_steps(2)
        self.assertEqual(batch["state"], "needs_review")
        self.assertEqual(batch["missing_count"], 3)
        self.assertEqual(len(self.transport.scans), 3)
        self.assertFalse(batch["attempts"])

    def test_missing_color_does_not_block_available_colors(self):
        self.transport.colors = ["red", "blue"]
        self.start(("green", "red", "blue"))
        batch = self.run_steps(9)
        self.assertEqual({a["color"] for a in batch["attempts"]}, {"red", "blue"})
        self.assertEqual(batch["state"], "needs_review")
        self.assertEqual(sum(t["state"] == "completed" for t in batch["targets"]), 2)

    def test_low_score_neither_confirms_absence_nor_triggers_retry(self):
        self.start()
        self.transport.keep = True
        self.run_steps(1)
        def low(tensor):
            rows = self.transport.infer(tensor)
            rows[:, :, 4] = 0.3
            return rows
        self.transport.scanner.inference = low
        batch = self.run_steps(4)
        self.assertEqual(batch["state"], "needs_review")
        self.assertEqual(batch["targets"][0]["state"], "unknown")
        self.assertEqual(len(batch["attempts"]), 1)

    def test_weak_frame_resets_consecutive_absence(self):
        self.start()
        self.run_steps(2)
        self.transport.colors = ["red"]
        original = self.transport.scanner.inference
        def weak(tensor):
            rows = original(tensor)
            rows[:, :, 4] = 0.3
            return rows
        self.transport.scanner.inference = weak
        batch = self.run_steps(1)
        self.assertEqual(batch["attempts"][0]["clear_count"], 0)
        self.transport.colors = []
        self.assertEqual(self.run_steps(1)["state"], "running")
        self.assertEqual(self.run_steps(1)["state"], "completed")

    def test_y_tie_uses_score_not_request_order(self):
        self.start(("red", "green"))
        self.transport.colors = ["red", "green"]
        def scores(tensor):
            rows = self.transport.infer(tensor)
            rows[0, 0, 4] = 0.7
            return rows
        self.transport.scanner.inference = scores
        self.assertEqual(self.run_steps(1)["attempts"][0]["color"], "green")

    def test_reappearance_revokes_success_and_reselects(self):
        self.start(("red", "green"))
        self.transport.colors = ["red"]
        self.run_steps(3)
        self.transport.colors = ["red", "green"]
        batch = self.run_steps(6)
        self.assertEqual(batch["state"], "completed")
        self.assertEqual([a["color"] for a in batch["attempts"]].count("red"), 2)
        self.assertTrue(any("重新出现" in e["reason"] for e in batch["events"]))

    def test_interrupted_verification_cannot_mark_success_or_replay(self):
        self.start()
        self.run_steps(2)
        self.stop()
        batch = self.run_steps(2)
        self.assertEqual(batch["state"], "stopped")
        self.assertEqual(batch["targets"][0]["state"], "unknown")
        self.assertEqual(len(self.transport.scans), 2)

    def test_same_color_ambiguity_requires_review(self):
        original = self.transport.scanner.inference

        def ambiguous(tensor):
            rows = original(tensor)
            other = rows.copy()
            other[:, :, 1] += 100
            return np.concatenate((rows, other), axis=1)

        self.transport.scanner.inference = ambiguous
        self.start()
        for _ in range(3):
            self.coordinator.step()
        batch = self.queries.batch(self.batch_id)
        self.assertEqual(batch["state"], "needs_review")
        self.assertIn("multiple", batch["reason"])
        self.assertEqual(len(self.transport.scans), 1)

    def test_outside_box_is_not_clipped_or_sent(self):
        original = self.transport.scanner.inference

        def outside(tensor):
            rows = original(tensor)
            rows[:, :, 0] = -10
            return rows

        self.transport.scanner.inference = outside
        self.start()
        for _ in range(3):
            self.coordinator.step()
        batch = self.queries.batch(self.batch_id)
        self.assertEqual(batch["state"], "needs_review")
        self.assertLess(batch["latest_scan"]["detections"][0]["bbox_px"][0], 0)
        self.assertTrue(all(c.action == "observe" for c in self.transport.commands))

    def test_scan_timeout_keeps_unresolved_scan_and_never_retries(self):
        self.start()
        with patch.object(
            self.transport, "scan", side_effect=TimeoutError("late scan")
        ) as scan:
            self.coordinator.step()
            self.coordinator.step()
            self.assertEqual(scan.call_count, 1)
        batch = self.queries.batch(self.batch_id)
        self.assertEqual(batch["state"], "needs_review")
        self.assertIsNone(batch["latest_scan"])
        with self.store.connection() as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT count(*) FROM scans WHERE status IS NULL"
                ).fetchone()[0],
                1,
            )

    def test_failed_sort_stops_remaining_targets(self):
        self.start(("red", "green"))
        self.transport.on_scan = lambda: setattr(
            self.transport,
            "outcome",
            MotionStatus("fixture", "failed", reason="invalid IK"),
        )
        self.coordinator.step()
        self.coordinator.step()
        batch = self.queries.batch(self.batch_id)
        self.assertEqual(batch["state"], "needs_review")
        self.assertEqual([t["state"] for t in batch["targets"]].count("failed"), 1)
        self.assertEqual(len(self.transport.commands), 2)

    def test_gripper_readback_failure_is_recorded_and_blocks_the_next_target(self):
        self.start(("red", "green"))
        actuator = self.transport.actuator
        readback = actuator.read_joints
        with patch.object(actuator, "read_joints",
                          side_effect=lambda: (*readback()[:5], 20)):
            self.coordinator.step()
            self.coordinator.step()

        batch = self.queries.batch(self.batch_id)
        self.assertEqual(batch["state"], "needs_review")
        self.assertEqual(len(self.transport.scans), 1)
        self.assertEqual([c.action for c in self.transport.commands], ["observe", "sort"])
        self.assertEqual(len(actuator.commands), 4)
        with self.store.connection() as conn:
            failure = conn.execute(
                "SELECT phase, error_code, reason FROM motions WHERE state = 'failed'"
            ).fetchone()
        self.assertEqual(tuple(failure)[:2], ("gripping", "observation_pose_mismatch"))
        self.assertIn("servo 6", failure["reason"])

    def test_stop_after_submission_waits_for_terminal_and_blocks_next_scan(self):
        self.start()
        original = self.transport.motion

        def moving(command, *, submitted, feedback, result):
            def accepted():
                submitted()
                self.stop()
                self.assertEqual(self.queries.batch(self.batch_id)["state"], "stopping")

            return original(
                command, submitted=accepted, feedback=feedback, result=result
            )

        self.transport.motion = moving
        self.coordinator.step()
        self.coordinator.step()
        self.assertEqual(self.queries.batch(self.batch_id)["state"], "stopped")
        self.assertEqual(self.transport.scans, [])
        self.assertEqual(len(self.transport.commands), 1)

    def test_restart_recovers_sent_observation_as_unknown_without_replay(self):
        self.start()
        self.store.prepare_motion(self.batch_id, "interrupted", "observe")
        self.store.motion_stage("interrupted", "sending")
        restarted = CoordinatorControl(Store(self.database))
        scheduler = BatchCoordinator(
            restarted,
            self.transport,
            self.coordinator.localizer,
            self.root / "images",
            config_sha256=self.transport.config.sha256,
            model_version="fixture-model",
            adoption_threshold=0.5,
        )
        scheduler.step()
        self.assertEqual(self.queries.batch(self.batch_id)["state"], "needs_review")
        self.assertEqual(self.transport.commands, [])
        with self.store.connection() as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT state FROM motions WHERE command_id='interrupted'"
                ).fetchone()[0],
                "unknown",
            )

    def test_stop_during_scan_archives_late_response_and_never_sorts(self):
        self.start()
        self.transport.on_scan = self.stop
        self.coordinator.step()
        batch = self.queries.batch(self.batch_id)
        self.assertEqual(batch["state"], "stopped")
        self.assertEqual(batch["latest_scan"]["status"], "OK")
        self.assertEqual(len(self.transport.commands), 1)

    def test_lease_expiry_during_scan_prevents_next_motion(self):
        self.start()
        self.transport.on_scan = lambda: self.clock.__setitem__(0, 111)
        self.coordinator.step()
        self.assertEqual(self.queries.batch(self.batch_id)["state"], "stopped")
        self.assertEqual(len(self.transport.commands), 1)

    def test_terminal_before_submission_ack_does_not_regress(self):
        self.start()
        self.transport.early_result = True
        for _ in range(3):
            self.coordinator.step()
        self.assertEqual(self.coordinator.fault, "")
        self.assertEqual(self.queries.batch(self.batch_id)["state"], "completed")

    def test_sending_is_durable_before_any_transport_call(self):
        self.start()

        def check(command):
            with self.store.connection() as conn:
                self.assertEqual(
                    conn.execute(
                        "SELECT submission FROM motions WHERE command_id=?",
                        (command.command_id,),
                    ).fetchone()[0],
                    "sending",
                )

        self.transport.on_motion = check
        self.coordinator.step()
        self.assertEqual(self.coordinator.fault, "")

    def test_sending_write_failure_never_calls_transport(self):
        self.start()
        with patch.object(
            self.store,
            "motion_stage",
            side_effect=sqlite3.OperationalError("disk full"),
        ):
            self.coordinator.step()
        self.assertTrue(self.coordinator.fault)
        self.assertEqual(self.transport.commands, [])

    def test_unknown_observation_stops_and_does_not_scan_or_replay(self):
        self.start()
        self.transport.outcome = MotionStatus("fixture", "unknown", reason="link lost")
        self.coordinator.step()
        self.coordinator.step()
        self.assertEqual(self.queries.batch(self.batch_id)["state"], "needs_review")
        self.assertEqual(len(self.transport.commands), 1)
        self.assertEqual(self.transport.scans, [])

    def test_wrong_config_archive_blocks_localization(self):
        self.start()
        self.coordinator.config_sha256 = "b" * 64
        self.coordinator.step()
        self.assertEqual(self.queries.batch(self.batch_id)["state"], "needs_review")
        self.assertEqual(len(self.transport.commands), 1)

    def test_capture_failure_is_archived_and_blocks_batch(self):
        self.start()
        self.transport.scanner.camera = lambda: (_ for _ in ()).throw(
            OSError("camera lost")
        )
        self.coordinator.step()
        batch = self.queries.batch(self.batch_id)
        self.assertEqual(batch["state"], "needs_review")
        self.assertEqual(batch["latest_scan"]["status"], "CAPTURE_ERROR")
        self.assertIsNone(batch["latest_scan"]["captured_at"])


if __name__ == "__main__":
    unittest.main()
