"""Real temporary SQLite, deterministic clocks, no ROS/camera/arm imports."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))

from dofbot_sorting.backend_contracts import BackendError, Control, utc_now
from dofbot_sorting.control import CoordinatorControl
from dofbot_sorting.storage import Queries, Store, initialize_database


class BackendFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "records.sqlite"
        initialize_database(self.path)
        self.store, self.queries = Store(self.path), Queries(self.path)
        self.clock = [100.0]
        self.service = CoordinatorControl(self.store, probe=self.probe, monotonic=lambda: self.clock[0])
        self.service.session("query", "page")
        self.service.session("claim", "page")

    def probe(self):
        now = utc_now()
        return {"ready": True, "checked_at": now, "placement_instructions": ["verified fixture only"],
                "devices": [{"id": d, "ready": True, "checked_at": now, "reason": "verified fixture"}
                            for d in ("camera", "inference", "arm", "calibration", "storage")]}

    def start(self, request_id="start1", colors=("red", "green")):
        return self.service.control(Control(request_id, "page", "start", colors))

    def scan(self, batch_id, scan_id="scan1"):
        self.store.reserve_scan(batch_id, scan_id)
        result = {"batch_id": batch_id, "scan_id": scan_id, "status": "OK", "reason": "", "captured_at": utc_now(),
                  "model_version": "fixture", "calibration_version": "fixture", "detections": [],
                  "original": {"width": 20, "height": 12, "image_space_id": "raw"},
                  "annotated": {"width": 10, "height": 6, "image_space_id": "calibrated"}}
        self.store.save_scan(batch_id, scan_id, result)
        return result

    def motion(self, batch_id, stage="submitted"):
        self.scan(batch_id)
        target = self.queries.batch(batch_id)["targets"][0]
        self.store.prepare_motion(batch_id, "command1", "sort", target_id=target["target_id"], scan_id="scan1",
                                  parameters={"pick_mm": {"x": 1, "y": 2, "z": 3}, "bin_id": {"green": "kitchen", "red": "harmful"}[target["color"]]})
        if stage != "prepared":
            self.store.motion_stage("command1", "sending")
        if stage == "submitted":
            self.store.motion_stage("command1", "submitted")
        return target


class StorageTests(BackendFixture):
    def test_initialization_is_explicit_and_exclusive_and_readonly_is_enforced(self):
        with self.assertRaises(FileExistsError):
            initialize_database(self.path)
        with self.assertRaises(sqlite3.OperationalError):
            Queries(self.root / "missing.sqlite").current()
        with self.queries.connection() as conn:
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("DELETE FROM batches")

    def test_start_is_atomic_idempotent_and_keeps_original_decision(self):
        first = self.start()
        self.assertTrue(first["accepted"])
        batch_id = first["batch_id"]
        self.assertEqual(len(self.queries.batch(batch_id)["targets"]), 2)
        self.service.control(Control("stop1", "page", "stop", batch_id=batch_id))
        self.assertEqual(self.start(), first)
        self.assertEqual(first["state"], "running")
        with self.assertRaises(BackendError):
            self.start(colors=("blue",))
        self.assertEqual(self.queries.history()["total"], 1)

    def test_transaction_rolls_back_batch_and_targets_when_event_write_fails(self):
        original = self.store.event
        self.store.event = lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("simulated disk failure"))
        with self.assertRaises(sqlite3.OperationalError):
            self.start()
        self.store.event = original
        self.assertEqual(self.queries.history()["total"], 0)
        self.assertEqual(self.service.request_status("start1", "page")["resolution"], "not_found")
        self.assertTrue(self.store.faulted)
        self.assertFalse(self.service.readiness()["ready"])
        with self.assertRaises(sqlite3.OperationalError):
            self.start("after-fault")

    def test_idle_heartbeat_and_bad_batch_do_not_allow_lease_revival(self):
        self.clock[0] += 9
        self.assertTrue(self.service.heartbeat("", "page")["accepted"])
        self.clock[0] += 9
        self.assertEqual(self.service.session("query", "page")["role"], "controller")
        self.assertFalse(self.service.heartbeat("wrong-batch", "page")["accepted"])
        self.clock[0] += 2
        self.assertFalse(self.service.heartbeat("", "page")["accepted"])
        self.assertFalse(self.service.session("claim", "page")["accepted"])

    def test_recheck_skip_and_finish_preserve_non_anomalous_completion(self):
        batch_id = self.start(colors=("red",))["batch_id"]
        target = self.queries.batch(batch_id)["targets"][0]["target_id"]
        self.store.set_phase(batch_id, "recognizing")
        with self.assertRaises(ValueError):
            self.store.skip_target(batch_id, target, "not found")
        with self.assertRaises(ValueError):
            self.store.finish_batch(batch_id)
        self.scan(batch_id)
        self.store.record_recheck(batch_id, target, "scan1")
        with self.assertRaises(ValueError):
            self.store.record_recheck(batch_id, target, "scan1")
        self.store.skip_target(batch_id, target, "not found after one recheck")
        self.store.finish_batch(batch_id)
        batch = self.queries.batch(batch_id)
        self.assertEqual(batch["state"], "completed_with_skips")
        self.assertFalse(batch["has_anomaly"])
        self.assertIsNone(batch["phase"])
        self.assertIsNotNone(batch["ended_at"])

    def test_terminal_result_is_immutable_and_recovery_preserves_it(self):
        batch_id = self.start()["batch_id"]
        target = self.motion(batch_id)
        self.store.motion_feedback("command1", "running", "gripping")
        self.store.motion_feedback("command1", "accepted", "")
        self.assertEqual(self.queries.batch(batch_id)["action_detail"], "gripping")
        self.store.motion_result("command1", "completed")
        self.store.motion_result("command1", "completed")
        with self.assertRaises(ValueError):
            self.store.motion_result("command1", "unknown", reason="late timeout")
        CoordinatorControl(self.store)
        final = self.queries.batch(batch_id)
        self.assertEqual(next(t["state"] for t in final["targets"] if t["target_id"] == target["target_id"]), "completed")
        self.assertEqual(final["state"], "needs_review")

    def test_wal_reader_sees_one_revision_during_committed_writer_updates(self):
        batch_id = self.start()["batch_id"]
        with self.queries.connection() as reader:
            before = self.queries._batch(reader, reader.execute("SELECT * FROM batches").fetchone())
            with ThreadPoolExecutor(1) as pool:
                pool.submit(self.store.set_phase, batch_id, "recognizing").result(timeout=3)
            during = self.queries._batch(reader, reader.execute("SELECT * FROM batches").fetchone())
            self.assertEqual(before, during)
        after = self.queries.batch(batch_id)
        self.assertGreater(after["revision"], before["revision"])
        self.assertEqual(after["events"][-1]["phase"], "recognizing")

    def test_stale_readiness_and_no_verified_adapters_reject_start(self):
        default = CoordinatorControl(self.store)
        default.session("claim", "new-page")
        self.assertFalse(default.control(Control("unready", "new-page", "start", ("red",)))["accepted"])
        raw = self.probe()
        raw["devices"][0]["checked_at"] = "2020-01-01T00:00:00Z"
        default.probe = lambda: raw
        self.assertFalse(default.readiness()["ready"])

    def test_resolve_and_late_control_race_has_one_authoritative_decision(self):
        request = Control("racing", "page", "start", ("red",))
        with ThreadPoolExecutor(2) as pool:
            a = pool.submit(self.service.control, request)
            b = pool.submit(self.service.control, request, resolve=True)
            self.assertEqual(a.result(), b.result())
        self.assertLessEqual(self.queries.history()["total"], 1)
        self.service.control(Control("cancelled", "page", "start", ("blue",)), resolve=True)
        self.assertFalse(self.service.control(Control("cancelled", "page", "start", ("blue",)))["accepted"])

    def test_reader_does_not_renew_or_claim_and_expiry_stops_without_implicit_takeover(self):
        batch_id = self.start()["batch_id"]
        self.service.session("query", "other")
        self.assertFalse(self.service.session("claim", "other")["accepted"])
        self.assertFalse(self.service.heartbeat(batch_id, "other")["accepted"])
        self.clock[0] += 11
        self.service.session("query", "page")
        self.assertEqual(self.queries.batch(batch_id)["state"], "stopped")
        self.assertEqual(self.service.session("query", "page")["role"], "reader")
        self.assertFalse(self.service.session("claim", "page")["accepted"])
        self.assertTrue(self.service.session("claim", "other")["accepted"])

    def test_stop_submitted_waits_for_result_and_preserves_unknown_review(self):
        batch_id = self.start()["batch_id"]
        target = self.motion(batch_id)
        self.assertEqual(self.service.control(Control("stop", "page", "stop", batch_id=batch_id))["state"], "stopping")
        self.store.motion_result("command1", "unknown", reason="response lost")
        self.assertEqual(self.queries.batch(batch_id)["state"], "needs_review")
        self.assertTrue(self.service.control(Control("review", "page", "close_review", batch_id=batch_id, review_note="现场检查并取走积木"))["accepted"])
        final = self.queries.batch(batch_id)
        self.assertTrue(final["has_anomaly"])
        self.assertEqual(next(t for t in final["targets"] if t["target_id"] == target["target_id"])["state"], "unknown")

    def test_recovery_windows_preserve_confirmed_terminal_and_do_not_replay(self):
        for stage in ("prepared", "sending", "submitted"):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "db.sqlite"
                initialize_database(path)
                old_store, old_queries, old_service = self.store, self.queries, self.service
                self.store, self.queries = Store(path), Queries(path)
                self.service = CoordinatorControl(self.store, probe=self.probe)
                self.service.session("claim", "page")
                batch_id = self.start()["batch_id"]
                target = self.motion(batch_id, stage)
                restarted = CoordinatorControl(self.store, probe=self.probe)
                batch = self.queries.batch(batch_id)
                self.assertEqual(batch["state"], "needs_review")
                state = next(t["state"] for t in batch["targets"] if t["target_id"] == target["target_id"])
                self.assertEqual(state, "skipped" if stage == "prepared" else "unknown")
                self.assertEqual(restarted.session("query", "page")["role"], "reader")
                self.store, self.queries, self.service = old_store, old_queries, old_service

    def test_foreign_keys_reject_cross_batch_events_and_duplicate_event_conflict(self):
        batch_id = self.start()["batch_id"]
        target = self.queries.batch(batch_id)["targets"][0]["target_id"]
        with self.store.connection(write=True) as conn:
            self.assertTrue(self.store.event(conn, batch_id, "pending", target_id=target, event_id="event1", occurred_at="2026-11-06T00:00:00Z"))
            self.assertFalse(self.store.event(conn, batch_id, "pending", target_id=target, event_id="event1", occurred_at="2026-11-06T00:00:00Z"))
            with self.assertRaises(ValueError):
                self.store.event(conn, batch_id, "pending", "different", target_id=target, event_id="event1", occurred_at="2026-11-06T00:00:00Z")
        self.service.control(Control("stop", "page", "stop", batch_id=batch_id))
        other = self.start("start2")["batch_id"]
        with self.assertRaises(sqlite3.IntegrityError), self.store.connection(write=True) as conn:
            self.store.event(conn, other, "pending", target_id=target)

    def test_scan_preserves_signed_boxes_multiple_same_color_and_capture_errors(self):
        batch_id = self.start()["batch_id"]
        self.store.reserve_scan(batch_id, "scan1")
        result = {"batch_id": batch_id, "scan_id": "scan1", "status": "OK", "captured_at": utc_now(),
                  "detections": [{"detection_id": d, "color": "red", "bbox_px": [-5, -1, 50, 30], "score": 0.9} for d in ("a", "b")]}
        self.store.save_scan(batch_id, "scan1", result)
        scan = self.queries.batch(batch_id)["latest_scan"]
        self.assertEqual(len(scan["detections"]), 2)
        self.assertEqual(scan["detections"][0]["bbox_px"], [-5, -1, 50, 30])
        self.store.reserve_scan(batch_id, "scan2")
        self.store.save_scan(batch_id, "scan2", {"batch_id": batch_id, "scan_id": "scan2", "status": "CAPTURE_ERROR", "captured_at": None, "reason": "camera failure"})
        batch = self.queries.batch(batch_id)
        self.assertIsNone(batch["latest_scan"]["captured_at"])
        self.assertEqual(batch["state"], "needs_review")

    def test_invalid_detections_never_commit_or_silently_truncate_coordinates(self):
        batch_id = self.start()["batch_id"]
        self.store.reserve_scan(batch_id, "scan1")
        for box, score in (([0, 0, 2**53, 10], 0.9), ([False, 0, 10, 10], 0.9),
                           ([0, 0, 10, 10], float("nan")), ([0, 0, 10, 10], float("inf")),
                           ([1, 0, 1, 10], 0.9)):
            with self.subTest(box=box, score=score), self.assertRaises(ValueError):
                self.store.save_scan(batch_id, "scan1", {
                    "batch_id": batch_id, "scan_id": "scan1", "status": "OK", "captured_at": utc_now(),
                    "detections": [{"detection_id": "a", "color": "red", "bbox_px": box, "score": score}],
                })
        self.assertIsNone(self.queries.batch(batch_id)["latest_scan"])
        self.assertFalse(self.store.faulted)

    def test_history_filters_literals_timezone_and_total_in_same_transaction(self):
        batch_id = self.start()["batch_id"]
        self.service.control(Control("stop", "page", "stop", batch_id=batch_id))
        with self.store.connection(write=True) as conn:
            conn.execute("UPDATE batches SET started_at='2026-11-05T16:00:00.000000+00:00'")
        self.assertEqual(self.queries.history(from_date="2026-11-06", to_date="2026-11-06")["total"], 1)
        self.assertEqual(self.queries.history(from_date="2026-11-06", timezone_name="UTC")["total"], 0)
        self.assertEqual(self.queries.history(search="%")["total"], 0)
        self.assertEqual(self.queries.history(page=3)["items"], [])
        self.assertEqual(self.queries.history(anomaly=True)["total"], 0)


if __name__ == "__main__":
    unittest.main()
