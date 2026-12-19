"""HTTP contract tests use real SQLite and an injected no-device coordinator."""

import json
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import unittest
import importlib.util

if importlib.util.find_spec("fastapi") is None or importlib.util.find_spec("PIL") is None or importlib.util.find_spec("httpx") is None:
    raise unittest.SkipTest("HTTP suite requires requirements-backend-test.txt; minimal ROS-only environments run storage tests")

from test_backend_storage import BackendFixture
from dofbot_sorting.backend_contracts import BackendError, Control, utc_now
from dofbot_sorting.http_api import create_app
from fastapi.testclient import TestClient
from PIL import Image


class HttpTests(BackendFixture):
    def setUp(self):
        super().setUp()
        self.service.session("release", "page")
        self.static = self.root / "static"
        self.static.mkdir()
        (self.static / "index.html").write_text("<html>fixture console</html>", encoding="utf-8")
        self.app = create_app(self.queries, self.service, image_root=self.root / "images",
                              static_root=self.static, allowed_origins=["http://testserver"], page_secret=b"fixture-key-" + b"x" * 32)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.identity = self.client.get("/api/v1/session").json()
        self.sid = self.identity["session"]["session_id"]
        self.headers = {"Authorization": "Bearer " + self.identity["page_token"], "Origin": "http://testserver"}

    def claim(self):
        return self.client.post("/api/v1/session/claim", headers=self.headers)

    def api_start(self, rid="api-start"):
        body = {"request_id": rid, "session_id": self.sid, "action": "start", "expected_colors": ["red"]}
        return self.client.post("/api/v1/control", json=body, headers=self.headers)

    def test_bootstrap_is_reader_and_mutations_require_origin_and_signed_page(self):
        self.assertEqual(self.identity["session"]["role"], "reader")
        self.assertEqual(self.client.post("/api/v1/session/claim").status_code, 403)
        self.assertEqual(self.client.post("/api/v1/session/claim", headers={"Authorization": self.headers["Authorization"], "Origin": "http://evil"}).status_code, 403)
        self.assertFalse(self.api_start().json()["accepted"])
        self.assertEqual(self.claim().json()["role"], "controller")
        other = self.client.get("/api/v1/session").json()
        denied = self.client.post("/api/v1/control", json={"request_id": "forged", "session_id": self.sid, "action": "start", "expected_colors": ["red"]},
                                  headers={**self.headers, "Authorization": "Bearer " + other["page_token"]})
        self.assertEqual(denied.status_code, 403)

    def test_web_restart_keeps_page_ownership_and_pending_request_reconciliation(self):
        self.claim()
        self.api_start()
        restored = create_app(self.queries, self.service, image_root=self.root / "images",
                              allowed_origins=["http://testserver"], page_secret=b"fixture-key-" + b"x" * 32)
        with TestClient(restored) as client:
            session = client.get("/api/v1/session", headers=self.headers).json()["session"]
            self.assertEqual(session["session_id"], self.sid)
            self.assertEqual(session["role"], "controller")
            decision = client.get("/api/v1/control-requests/api-start", headers=self.headers).json()
            self.assertEqual(decision["resolution"], "accepted")
        self.assertEqual(self.queries.history()["total"], 1)

    def test_snapshot_control_history_and_not_found_contract(self):
        self.claim()
        response = self.api_start()
        self.assertEqual(response.status_code, 200)
        batch_id = response.json()["batch_id"]
        snapshot = self.client.get("/api/v1/snapshot", headers=self.headers)
        self.assertEqual(snapshot.headers["cache-control"], "no-store")
        self.assertEqual(snapshot.json()["batch"]["batch_id"], batch_id)
        self.assertFalse(snapshot.json()["readiness"]["ready"])
        self.assertEqual(self.client.get("/api/v1/batch", params={"batch_id": batch_id}).json()["targets"][0]["state"], "pending")
        self.assertEqual(self.client.get("/api/v1/batches").json()["total"], 1)
        self.assertEqual(self.client.get("/api/v1/batch?batch_id=absent").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/control-requests/api-start", headers=self.headers).json()["resolution"], "accepted")
        conflict = self.client.post("/api/v1/control", json={"request_id": "api-start", "session_id": self.sid,
                                   "action": "start", "expected_colors": ["blue"]}, headers=self.headers)
        self.assertEqual(conflict.status_code, 409)
        self.assertFalse(conflict.json()["accepted"])
        self.assertEqual(conflict.json()["request_id"], "api-start")

    def test_resolve_blocks_late_request_and_not_found_is_not_a_rejection(self):
        self.claim()
        status = self.client.get("/api/v1/control-requests/missing", headers=self.headers).json()
        self.assertEqual(status, {"request_id": "missing", "resolution": "not_found", "result": None})
        body = {"request_id": "missing", "session_id": self.sid, "action": "start", "expected_colors": ["red"]}
        result = self.client.post("/api/v1/control-requests/missing/resolve", json=body, headers=self.headers)
        self.assertEqual(result.json()["resolution"], "rejected")
        late = self.client.post("/api/v1/control", json=body, headers=self.headers)
        self.assertEqual(late.status_code, 409)
        self.assertEqual(self.queries.history()["total"], 0)

    def test_heartbeat_expiry_get_does_not_renew_and_active_release_is_rejected(self):
        self.claim()
        self.clock[0] += 9
        self.client.get("/api/v1/snapshot", headers=self.headers)
        self.clock[0] += 2
        self.assertEqual(self.client.get("/api/v1/snapshot", headers=self.headers).json()["session"]["role"], "reader")
        self.assertEqual(self.client.post("/api/v1/heartbeat", json={"session_id": self.sid}, headers=self.headers).status_code, 409)

    def test_invalid_parameters_and_non_finite_or_oversize_values(self):
        for query in ("page=0", "page=abc", "page_size=51", "timezone=NotAZone", "from=2026-11-07&to=2026-11-06", "state=idle"):
            self.assertEqual(self.client.get("/api/v1/batches?" + query).status_code, 422, query)
        self.claim()
        for colors in (["red", "red"], ["pink"], []):
            response = self.client.post("/api/v1/control", json={"request_id": "bad", "session_id": self.sid, "action": "start", "expected_colors": colors}, headers=self.headers)
            self.assertEqual(response.status_code, 422)

    def test_unsupported_database_schema_is_dependency_failure_without_auto_upgrade(self):
        with self.store.connection(write=True) as conn:
            conn.execute("PRAGMA user_version=99")
        result = self.client.get("/api/v1/batches")
        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.json()["code"], "storage_unavailable")
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 99)

    def test_images_verify_metadata_dimensions_and_do_not_fallback(self):
        self.claim()
        batch_id = self.api_start().json()["batch_id"]
        result = self.scan(batch_id)
        folder = self.root / "images/scan1"
        folder.mkdir(parents=True)
        (folder / "scan.json").write_text(json.dumps(result), encoding="utf-8")
        Image.new("RGB", (20, 12), "red").save(folder / "original.png")
        Image.new("RGB", (10, 6), "red").save(folder / "annotated.png")
        response = self.client.get("/api/v1/images/scan1/original")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "image/png")
        self.assertEqual(self.client.get("/api/v1/images/scan1/annotated").status_code, 200)
        (folder / "annotated.png").write_bytes(b"bad image")
        self.assertEqual(self.client.get("/api/v1/images/scan1/annotated").status_code, 500)
        (folder / "original.png").unlink()
        self.assertEqual(self.client.get("/api/v1/images/scan1/original").status_code, 404)
        (folder / "scan.json").write_text('{}', encoding="utf-8")
        self.assertEqual(self.client.get("/api/v1/images/scan1/annotated").status_code, 500)
        self.assertEqual(self.client.get("/api/v1/images/missing/original").status_code, 404)

    def test_frontend_runtime_config_is_json_without_cache_and_reads_current_file(self):
        config = {"routes": None, "requestTimeoutMs": 6000, "pollIntervalMs": 1000}
        config_file = self.static / "console-config.json"
        config_file.write_text(json.dumps(config), encoding="utf-8")
        response = self.client.get("/console-config.json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/json")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json(), config)
        config["pollIntervalMs"] = 2000
        config_file.write_text(json.dumps(config), encoding="utf-8")
        self.assertEqual(self.client.get("/console-config.json").json(), config)

    def test_missing_frontend_runtime_config_returns_json_error_without_cache(self):
        response = self.client.get("/console-config.json")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.headers["content-type"], "application/json")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json()["code"], "not_found")

    def test_frontend_serves_offline_voice_assets(self):
        for path, content, content_type in (
            ("voice/speech-worker.js", b"self.onmessage = () => {};", "javascript"),
            ("voice/sherpa/runtime/prebuilt/asr.wasm", b"\x00asm", "application/wasm"),
        ):
            asset = self.static / path
            asset.parent.mkdir(parents=True, exist_ok=True)
            asset.write_bytes(content)
            with self.subTest(path=path):
                response = self.client.get("/" + path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(content_type, response.headers["content-type"])
                self.assertEqual(response.content, content)
        missing = self.client.get("/voice/absent.js")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["code"], "not_found")

    def test_api_and_asset_errors_never_return_spa_html(self):
        (self.static / "private.json").write_text('{"private": true}', encoding="utf-8")
        for url in ("/", "/monitor", "/records"):
            self.assertEqual(self.client.get(url).status_code, 200)
        for url in ("/api/v1/absent", "/assets/absent.js", "/foo", "/images/absent.png", "/private.json"):
            result = self.client.get(url)
            self.assertEqual(result.status_code, 404)
            self.assertIn("code", result.json())

    def vision_archive(self, batch_id, *, status="OK"):
        """PR #23 ScanResult + evidence, including its separate raw/calibrated spaces."""
        meta = {"batch_id": batch_id, "scan_id": "scan1", "status": status, "reason": "",
                "captured_at": utc_now() if status == "OK" else "", "image_space": "rectified-v1",
                "model_version": "fixture-model", "calibration_version": "fixture-calibration",
                "detections": [{"detection_id": "candidate-1", "color": "red", "bbox_px": [-2, 0, 5, 6], "score": 0.9}] if status == "OK" else [],
                "original_image_ref": "scan1/original.png" if status == "OK" else "",
                "annotated_image_ref": "scan1/annotated.png" if status == "OK" else "",
                "timings_ms": {"total": 3.0}, "config_sha256": "a" * 64,
                "configuration": {"raw_size": [20, 12], "image_size": [10, 6],
                                  "raw_image_space": "camera-raw-v1", "image_space": "rectified-v1",
                                  "calibration_version": "fixture-calibration"}}
        folder = self.root / "images/scan1"
        folder.mkdir(parents=True)
        (folder / "scan.json").write_text(json.dumps(meta), encoding="utf-8")
        if status == "OK":
            Image.new("RGB", (20, 12), "red").save(folder / "original.png")
            Image.new("RGB", (10, 6), "red").save(folder / "annotated.png")
        return meta, folder

    def test_pr23_archive_is_verified_and_preserves_both_image_spaces(self):
        self.claim()
        batch_id = self.api_start().json()["batch_id"]
        meta, folder = self.vision_archive(batch_id)
        self.store.reserve_scan(batch_id, "scan1")
        self.assertTrue(self.store.archive_scan(batch_id, "scan1", meta, self.root / "images"))
        scan = self.client.get("/api/v1/batch", params={"batch_id": batch_id}).json()["latest_scan"]
        self.assertEqual(scan["original"]["image_space_id"], "camera-raw-v1")
        self.assertEqual(scan["annotated"]["image_space_id"], "rectified-v1")
        self.assertEqual(scan["detections"][0]["bbox_px"], [-2, 0, 5, 6])
        self.assertEqual(self.client.get(scan["original"]["url"]).status_code, 200)
        # Same dimensions, different pixels: verification must cover file content.
        Image.new("RGB", (20, 12), "blue").save(folder / "original.png")
        self.assertEqual(self.client.get(scan["original"]["url"]).status_code, 500)

    def test_inconsistent_pr23_response_cannot_turn_into_empty_success(self):
        self.claim()
        batch_id = self.api_start().json()["batch_id"]
        meta, _ = self.vision_archive(batch_id)
        self.store.reserve_scan(batch_id, "scan1")
        meta["detections"] = []
        self.assertFalse(self.store.archive_scan(batch_id, "scan1", meta, self.root / "images"))
        batch = self.queries.batch(batch_id)
        self.assertEqual(batch["state"], "needs_review")
        self.assertEqual(batch["latest_scan"]["status"], "IMAGE_SAVE_ERROR")
        self.assertIsNone(batch["latest_scan"]["original"])
        self.assertIsNone(batch["latest_scan"]["captured_at"])

    def test_failed_pr23_capture_keeps_null_capture_time_and_no_images(self):
        self.claim()
        batch_id = self.api_start().json()["batch_id"]
        meta, _ = self.vision_archive(batch_id, status="CAPTURE_ERROR")
        self.store.reserve_scan(batch_id, "scan1")
        self.assertFalse(self.store.archive_scan(batch_id, "scan1", meta, self.root / "images"))
        scan = self.queries.batch(batch_id)["latest_scan"]
        self.assertEqual(scan["status"], "CAPTURE_ERROR")
        self.assertIsNone(scan["captured_at"])
        self.assertIsNone(scan["annotated"])

    def test_coordinator_offline_still_allows_history_without_implicit_mock(self):
        self.claim()
        self.api_start()
        self.service.session = lambda *a: (_ for _ in ()).throw(BackendError("unavailable", "coordinator unavailable", 503))
        self.service.readiness = lambda: (_ for _ in ()).throw(BackendError("unavailable", "coordinator unavailable", 503))
        response = self.client.get("/api/v1/snapshot", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["readiness"]["ready"])
        self.assertEqual(response.json()["session"]["role"], "reader")
        self.assertEqual(self.client.get("/api/v1/batches").json()["total"], 1)

    def test_control_timeout_keeps_request_id_and_read_status_is_authoritative(self):
        self.claim()
        original = self.service.control
        def accepted_but_lost(request, **kwargs):
            original(request, **kwargs)
            raise BackendError("timeout", "response not received; reconcile", 504)
        self.service.control = accepted_but_lost
        response = self.api_start()
        self.assertEqual(response.status_code, 504)
        self.assertEqual(response.json()["request_id"], "api-start")
        self.assertEqual(self.client.get("/api/v1/control-requests/api-start", headers=self.headers).json()["resolution"], "accepted")
        self.assertEqual(self.queries.history()["total"], 1)


if __name__ == "__main__":
    unittest.main()
