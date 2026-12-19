"""SQLite writer for coordination, and separate short-lived read-only queries.

No constructor creates a database. Only initialize_database may install schema v2.
Connections belong to one operation/thread; notifications belong after commit.
"""

from contextlib import contextmanager, closing
from datetime import date, datetime, time, timedelta, timezone
import json
import math
from pathlib import Path
import sqlite3
from uuid import uuid4
from zoneinfo import ZoneInfo

from .backend_contracts import (
    BATCH_STATES, COLORS, MAX_SAFE_INTEGER, OPEN_STATES, PHASES,
    canonical, identifier, timestamp, utc_now,
)


def initialize_database(path):
    """Explicit offline create-only operation; never upgrade or overwrite a file."""
    path = Path(path).resolve()
    # Exclusive creation prevents concurrent initializers replacing an existing DB.
    with path.open("xb"):
        pass
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA synchronous=FULL")
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        connection.executescript("BEGIN IMMEDIATE;\n" + schema + "\nCOMMIT;")


class Database:
    def __init__(self, path, *, busy_timeout_ms=1000):
        self.path = Path(path).resolve()
        self.busy_timeout_ms = busy_timeout_ms

    @contextmanager
    def connection(self, *, write=False):
        # mode=rw also prevents accidental creation if configuration names a missing file.
        uri = self.path.as_uri() + ("?mode=rw" if write else "?mode=ro")
        with closing(sqlite3.connect(uri, uri=True, timeout=self.busy_timeout_ms / 1000)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute(f"PRAGMA busy_timeout={int(self.busy_timeout_ms)}")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version != 2 and (write or version != 1):
                raise sqlite3.OperationalError("use a new version 2 database for coordination; version 1 is read-only")
            if write:
                if conn.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                    raise sqlite3.OperationalError("database must use WAL")
                conn.execute("PRAGMA synchronous=FULL")
            else:
                conn.execute("PRAGMA query_only=ON")
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise


class Queries(Database):
    """HTTP only receives this object, never a writer handle."""

    @staticmethod
    def _scan(conn, scan):
        if scan is None or scan["status"] is None:
            return None
        result = {key: scan[key] for key in (
            "scan_id", "requested_at", "captured_at", "status", "reason", "model_version", "calibration_version")}
        result["detections"] = [{"detection_id": d["detection_id"], "color": d["color"],
                                 "bbox_px": [d["left_px"], d["top_px"], d["right_px"], d["bottom_px"]],
                                 "score": d["score"]} for d in conn.execute(
                                     "SELECT * FROM detections WHERE scan_id=? ORDER BY detection_id", (scan["scan_id"],))]
        for kind in ("original", "annotated"):
            info = json.loads(scan[kind + "_json"]) if scan[kind + "_json"] else None
            result[kind] = ({"url": f"/api/v1/images/{scan['scan_id']}/{kind}",
                             **{k: info[k] for k in ("width", "height", "image_space_id")}} if info else None)
        return result

    @classmethod
    def _batch(cls, conn, row):
        if row is None:
            return None
        result = {key: row[key] for key in (
            "batch_id", "state", "phase", "started_at", "updated_at", "ended_at", "reason", "review_note", "revision")}
        result["expected_colors"] = json.loads(row["expected_colors"])
        if "missing_count" in row.keys():
            result["missing_count"] = row["missing_count"]
            result["machine_reason"] = row["machine_reason"]
            result["max_attempts"] = max(3, 2 * len(result["expected_colors"]))
            result["attempts"] = []
            for attempt in conn.execute(
                "SELECT a.*,m.target_id,m.state AS motion_result,m.phase,m.reason,m.created_at AS started_at,"
                "m.parameters_json,t.color,d.score FROM grasp_attempts a JOIN motions m USING(command_id,batch_id) "
                "JOIN targets t USING(target_id,batch_id) LEFT JOIN detections d "
                "ON d.scan_id=a.before_scan_id AND d.detection_id=a.detection_id "
                "WHERE a.batch_id=? ORDER BY a.attempt_no", (row["batch_id"],)):
                item = dict(attempt)
                item["pick_mm"] = json.loads(item.pop("parameters_json"))["pick_mm"]
                result["attempts"].append(item)
        result["has_anomaly"] = bool(row["has_anomaly"])
        result["targets"] = [dict(t) for t in conn.execute(
            "SELECT target_id,color,state,reason,recheck_count,scan_id,command_id FROM targets WHERE batch_id=? ORDER BY target_id",
            (row["batch_id"],))]
        result["events"] = [dict(e) for e in conn.execute(
            "SELECT event_id,batch_id,scope,state,target_id,scan_id,command_id,garbage_class,phase,occurred_at,reason "
            "FROM events WHERE batch_id=? ORDER BY seq", (row["batch_id"],))]
        result["latest_scan"] = cls._scan(conn, conn.execute(
            "SELECT * FROM scans WHERE batch_id=? ORDER BY requested_at DESC,scan_id DESC LIMIT 1",
            (row["batch_id"],)).fetchone())
        motion = conn.execute("SELECT phase FROM motions WHERE batch_id=? AND submission!='terminal' LIMIT 1",
                              (row["batch_id"],)).fetchone()
        result["action_detail"] = motion["phase"] if motion else ""
        return result

    def display_target(self, batch_id):
        identifier(batch_id)
        with self.connection() as conn:
            row = conn.execute(
                "SELECT m.batch_id,m.target_id,m.command_id,m.parameters_json,"
                "b.state AS batch_state,t.state AS target_state,t.reason "
                "FROM motions m JOIN batches b USING(batch_id) JOIN targets t ON m.target_id=t.target_id "
                "WHERE m.batch_id=? AND m.action='sort' ORDER BY m.rowid DESC LIMIT 1", (batch_id,)).fetchone()
        if row is None:
            return None
        target = dict(row)
        target["pick_mm"] = json.loads(target.pop("parameters_json"))["pick_mm"]
        return target

    def batch(self, batch_id):
        identifier(batch_id)
        with self.connection() as conn:
            return self._batch(conn, conn.execute("SELECT * FROM batches WHERE batch_id=?", (batch_id,)).fetchone())

    def current(self):
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM batches ORDER BY CASE WHEN state IN ('running','stopping','needs_review') "
                               "THEN 0 ELSE 1 END,started_at DESC,batch_id DESC LIMIT 1").fetchone()
            return self._batch(conn, row)

    def history(self, *, search="", from_date="", to_date="", timezone_name="Asia/Shanghai", state="",
                anomaly=False, page=1, page_size=20):
        if state and state not in BATCH_STATES:
            raise ValueError("invalid batch state")
        if type(page) is not int or type(page_size) is not int or page < 1 or not 1 <= page_size <= 50:
            raise ValueError("invalid pagination")
        zone = ZoneInfo(timezone_name)
        start = date.fromisoformat(from_date) if from_date else None
        end = date.fromisoformat(to_date) if to_date else None
        if start and end and start > end:
            raise ValueError("from must not be after to")
        clauses, values = [], []
        if search.strip():
            clauses.append("instr(lower(batch_id),lower(?))>0")
            values.append(search.strip())  # instr treats %, _ and quotes literally.
        if start:
            clauses.append("started_at>=?")
            values.append(datetime.combine(start, time(), zone).astimezone(timezone.utc).isoformat(timespec="microseconds"))
        if end:
            clauses.append("started_at<?")
            values.append(datetime.combine(end + timedelta(days=1), time(), zone).astimezone(timezone.utc).isoformat(timespec="microseconds"))
        if state:
            clauses.append("state=?")
            values.append(state)
        if anomaly:
            clauses.append("has_anomaly=1")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.connection() as conn:
            total = conn.execute("SELECT count(*) FROM batches" + where, values).fetchone()[0]
            rows = conn.execute("SELECT * FROM batches" + where + " ORDER BY started_at DESC,batch_id DESC LIMIT ? OFFSET ?",
                                [*values, page_size, (page - 1) * page_size]).fetchall()
            return {"items": [self._batch(conn, row) for row in rows], "total": total, "page": page, "page_size": page_size}

    def image(self, scan_id, kind):
        identifier(scan_id)
        if kind not in ("original", "annotated"):
            raise ValueError("invalid image kind")
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM scans WHERE scan_id=?", (scan_id,)).fetchone()
            if row is None or not row[kind + "_json"]:
                return None
            return {"batch_id": row["batch_id"], "scan_id": scan_id,
                    "metadata": json.loads(row["metadata_json"]), **json.loads(row[kind + "_json"])}


class Store(Database):
    """Only the coordinating process owns a Store. Never construct it in FastAPI."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.faulted = False

    @contextmanager
    def connection(self, *, write=False):
        if write and self.faulted:
            raise sqlite3.OperationalError("writer fault latched; restart and inspection required")
        try:
            with super().connection(write=write) as conn:
                yield conn
        except (sqlite3.Error, OSError):
            if write:
                # A failed commit may have an uncertain durable outcome. Block
                # all later submissions, even if a caller catches this exception.
                self.faulted = True
            raise

    @staticmethod
    def event(conn, batch_id, state, reason="", *, target_id=None, scan_id=None, command_id=None,
              phase=None, event_id=None, occurred_at=None, garbage_class=None):
        event_id = event_id or uuid4().hex
        event = dict(event_id=identifier(event_id), batch_id=identifier(batch_id), scope="target" if target_id else "batch",
                     state=state, target_id=target_id, scan_id=scan_id, command_id=command_id,
                     garbage_class=garbage_class, phase=phase, occurred_at=timestamp(occurred_at or utc_now()), reason=reason)
        old = conn.execute("SELECT * FROM events WHERE event_id=?", (event_id,)).fetchone()
        if old:
            if any(old[key] != value for key, value in event.items()):
                raise ValueError("event_id conflict")
            return False
        conn.execute("INSERT INTO events(" + ",".join(event) + ") VALUES(" + ",".join("?" for _ in event) + ")", tuple(event.values()))
        return True

    @staticmethod
    def change_batch(conn, batch_id, state, reason="", *, now=None, review_note=None):
        if state not in BATCH_STATES:
            raise ValueError("invalid batch state")
        now = timestamp(now or utc_now())
        old = conn.execute("SELECT * FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
        if old is None:
            raise ValueError("batch not found")
        allowed = {"running": {"running", "stopping", "completed", "completed_with_skips", "stopped", "needs_review"},
                   "stopping": {"stopping", "stopped", "needs_review"}, "needs_review": {"needs_review", "stopped"}}
        if state not in allowed.get(old["state"], set()):
            raise ValueError("invalid batch transition")
        if state in ("completed", "completed_with_skips"):
            targets = [r[0] for r in conn.execute("SELECT state FROM targets WHERE batch_id=?", (batch_id,))]
            if not targets or any(s not in ("completed", "skipped") for s in targets):
                raise ValueError("batch still has unresolved targets")
            if (state == "completed") != all(s == "completed" for s in targets):
                raise ValueError("batch terminal state does not match targets")
        if state == "stopped" and conn.execute(
                "SELECT 1 FROM motions WHERE batch_id=? AND submission!='terminal'", (batch_id,)).fetchone():
            raise ValueError("cannot stop while an action is unresolved")
        if state in ("needs_review", "stopped"):
            # A finished motion without two valid post-frames is not a verified pick.
            for attempt in conn.execute(
                    "SELECT m.target_id,a.command_id,a.after_scan_id FROM grasp_attempts a JOIN motions m USING(command_id) "
                    "WHERE a.batch_id=? AND a.verification='checking'", (batch_id,)).fetchall():
                note = "视觉复核中断，结果待核对"
                conn.execute("UPDATE grasp_attempts SET verification='unknown',ended_at=? WHERE command_id=?",
                             (now, attempt["command_id"]))
                conn.execute("UPDATE targets SET state='unknown',reason=? WHERE target_id=?", (note, attempt["target_id"]))
                Store.event(conn, batch_id, "unknown", note, target_id=attempt["target_id"],
                            command_id=attempt["command_id"], scan_id=attempt["after_scan_id"])
        if state == "needs_review" and old["state"] != "needs_review":
            conn.execute("UPDATE batches SET machine_reason=? WHERE batch_id=?", (reason, batch_id))
        ended = now if state not in OPEN_STATES else None
        phase = old["phase"] if state in ("running", "stopping") else None
        conn.execute("UPDATE batches SET state=?,phase=?,reason=?,review_note=?,ended_at=?,updated_at=?,"
                     "has_anomaly=max(has_anomaly,?),revision=revision+1 WHERE batch_id=?",
                     (state, phase, reason, review_note if review_note is not None else old["review_note"], ended,
                      now, int(state == "needs_review"), batch_id))
        Store.event(conn, batch_id, state, reason, phase=phase, occurred_at=now)

    @staticmethod
    def skip_pending(conn, batch_id, reason):
        for row in conn.execute("SELECT target_id FROM targets WHERE batch_id=? AND state='pending'", (batch_id,)).fetchall():
            conn.execute("UPDATE targets SET state='skipped',reason=? WHERE target_id=?", (reason, row[0]))
            Store.event(conn, batch_id, "skipped", reason, target_id=row[0])

    def reserve_scan(self, batch_id, scan_id, *, requested_at=None):
        with self.connection(write=True) as conn:
            batch = conn.execute("SELECT state FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
            if batch is None or batch[0] != "running":
                raise ValueError("scan requires a running batch")
            conn.execute("INSERT INTO scans(scan_id,batch_id,requested_at) VALUES(?,?,?)",
                         (identifier(scan_id), batch_id, timestamp(requested_at or utc_now())))

    def archive_scan(self, batch_id, scan_id, response, image_root, *, evidence_check=None):
        """Coordinator hook: verify PR #23 files before committing any candidates.

        False means archive evidence failed and the batch now needs review.
        A storage exception propagates and latches the writer instead.
        """
        from .archives import ImageFiles
        from PIL import Image

        try:
            result, metadata = ImageFiles(image_root).read_scan(batch_id, scan_id, response)
            if result["status"] == "OK" and evidence_check is not None:
                evidence_check(metadata)
            self.save_scan(batch_id, scan_id, result, metadata=metadata)
        except (OSError, ValueError, KeyError, TypeError, Image.DecompressionBombError):
            self.save_scan(batch_id, scan_id, {
                "batch_id": batch_id, "scan_id": scan_id, "status": "IMAGE_SAVE_ERROR",
                "captured_at": None, "reason": "scan archive evidence missing, corrupt or inconsistent",
            })
            return False
        return result["status"] == "OK"

    def save_scan(self, batch_id, scan_id, result, *, metadata=None):
        """Low-level trusted writer hook; file-backed callers use archive_scan."""
        statuses = ("OK", "CAPTURE_ERROR", "INFERENCE_ERROR", "IMAGE_SAVE_ERROR")
        if result.get("status") not in statuses or result.get("scan_id") != scan_id or result.get("batch_id") != batch_id:
            raise ValueError("uncorrelated scan result")
        if not isinstance(result.get("reason", ""), str):
            raise ValueError("scan reason must be text")
        for key in ("model_version", "calibration_version"):
            if result.get(key) is not None and (not isinstance(result[key], str) or not result[key].strip()):
                raise ValueError("scan versions must be nonempty text or null")
        captured = timestamp(result["captured_at"]) if result.get("captured_at") else None
        if result["status"] == "OK" and not captured:
            raise ValueError("successful scan requires actual capture time")
        if result["status"] == "CAPTURE_ERROR" and captured is not None:
            raise ValueError("capture failure cannot invent capture time")
        images = {}
        for kind in ("original", "annotated"):
            image = result.get(kind)
            if image is not None:
                if any(type(image.get(k)) is not int or not 1 <= image[k] <= MAX_SAFE_INTEGER for k in ("width", "height")):
                    raise ValueError("invalid image dimensions")
                if not isinstance(image.get("image_space_id"), str) or not image["image_space_id"]:
                    raise ValueError("image space required")
                image = {k: image[k] for k in ("width", "height", "image_space_id", "sha256") if k in image}
            images[kind] = canonical(image) if image else None
        detections = result.get("detections", [])
        if result["status"] != "OK" and detections:
            raise ValueError("failed scan cannot provide usable detections")
        if len({d["detection_id"] for d in detections}) != len(detections):
            raise ValueError("duplicate detection ids")
        for d in detections:
            identifier(d["detection_id"])
            box = d["bbox_px"]
            if (d["color"] not in COLORS or len(box) != 4
                    or any(type(n) is not int or abs(n) > MAX_SAFE_INTEGER for n in box)
                    or box[0] >= box[2] or box[1] >= box[3]
                    or type(d["score"]) not in (float, int) or not math.isfinite(d["score"]) or not 0 <= d["score"] <= 1):
                raise ValueError("invalid detection")
        with self.connection(write=True) as conn:
            row = conn.execute("SELECT * FROM scans WHERE scan_id=? AND batch_id=?", (scan_id, batch_id)).fetchone()
            if row is None or row["status"] is not None:
                raise ValueError("scan absent or already archived")
            conn.execute("UPDATE scans SET captured_at=?,status=?,reason=?,model_version=?,calibration_version=?,"
                         "metadata_json=?,original_json=?,annotated_json=? WHERE scan_id=?",
                         (captured, result["status"], result.get("reason", ""), result.get("model_version"),
                          result.get("calibration_version"), canonical(metadata if metadata is not None else result),
                          images["original"], images["annotated"], scan_id))
            conn.executemany("INSERT INTO detections VALUES(?,?,?,?,?,?,?,?)", [
                (scan_id, d["detection_id"], d["color"], *d["bbox_px"], d["score"]) for d in detections])
            batch = conn.execute("SELECT state FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
            if batch[0] in ("running", "stopping") and result["status"] != "OK":
                self.change_batch(conn, batch_id, "needs_review", result.get("reason") or result["status"])
            else:
                conn.execute("UPDATE batches SET revision=revision+1,updated_at=? WHERE batch_id=?", (utc_now(), batch_id))

    def set_phase(self, batch_id, phase):
        if phase not in PHASES:
            raise ValueError("invalid batch phase")
        with self.connection(write=True) as conn:
            row = conn.execute("SELECT state FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
            if row is None or row[0] != "running":
                raise ValueError("phase requires running batch")
            now = utc_now()
            conn.execute("UPDATE batches SET phase=?,revision=revision+1,updated_at=? WHERE batch_id=?", (phase, now, batch_id))
            self.event(conn, batch_id, "running", phase=phase, occurred_at=now)

    def assess_frame(self, batch, scan_id, reliable, weak):
        """Apply one archived frame before selecting another command under the control lock."""
        batch_id = batch["batch_id"]
        now = utc_now()
        with self.connection(write=True) as conn:
            def update(target, state, note):
                conn.execute("UPDATE targets SET state=?,reason=?,scan_id=? WHERE target_id=?",
                             (state, note, scan_id, target["target_id"]))
                self.event(conn, batch_id, state, note, target_id=target["target_id"], scan_id=scan_id,
                           command_id=target["command_id"], phase="recognizing")
                target["state"] = state

            def progress(missing):
                conn.execute("UPDATE batches SET missing_count=?,revision=revision+1,updated_at=? WHERE batch_id=?",
                             (missing, now, batch_id))

            def wait_for_evidence(reason):
                missing = batch["missing_count"] + 1
                progress(missing)
                self.event(conn, batch_id, "running", f"{reason}（{missing}/3）", scan_id=scan_id, phase="recognizing")
                if missing >= 3:
                    prefix = "累计 3 次" if reason == "无法可靠复核目标" else "连续 3 次扫描"
                    self.change_batch(conn, batch_id, "needs_review", prefix + reason)

            targets = batch["targets"]
            for target in targets:
                if target["state"] == "completed" and target["color"] in reliable:
                    update(target, "pending", "已复核的颜色重新出现，重新定位")

            checking = next((t for t in targets if t["state"] == "processing"), None)
            if checking:
                attempt = batch["attempts"][-1]
                if (attempt["verification"] != "checking" or attempt["command_id"] != checking["command_id"]
                        or scan_id in (attempt["before_scan_id"], attempt["after_scan_id"])):
                    raise ValueError("uncorrelated or repeated verification frame")
                color = checking["color"]
                clear = 0 if color in reliable or color in weak else attempt["clear_count"] + 1
                if color in reliable:
                    verdict, state, note = "visible", "pending", "抓后仍检出，等待重新选择"
                elif clear == 2:
                    verdict, state, note = "passed", "completed", "连续两次未检出，视觉复核通过"
                else:
                    verdict, state = "checking", "processing"
                    note = "视觉复核 1/2，等待第二帧" if clear else "同色候选置信度不足，继续复核"
                conn.execute("UPDATE grasp_attempts SET verification=?,after_scan_id=?,clear_count=?,ended_at=? "
                             "WHERE command_id=?", (verdict, scan_id, clear, None if verdict == "checking" else now,
                                                   attempt["command_id"]))
                update(checking, state, note)
                if verdict == "checking":
                    if not clear:
                        wait_for_evidence("无法可靠复核目标")
                    # A single clear frame cannot erase previous inconclusive checks:
                    # weak/clear alternation must not scan forever.
                    return False

            pending = [t for t in targets if t["state"] == "pending"]
            suspect = [t for t in targets if t["state"] == "completed" and t["color"] in weak]
            if suspect:
                if batch["missing_count"] >= 2:
                    for target in suspect:
                        update(target, "unknown", "疑似重新出现，无法确认最终结果")
                wait_for_evidence("已复核颜色疑似重新出现")
                return False
            if not pending:
                progress(0)
                self.change_batch(conn, batch_id, "completed", "全部目标视觉复核通过")
                return False
            if len(batch["attempts"]) >= batch["max_attempts"]:
                for target in pending:
                    update(target, "failed" if target["command_id"] else "skipped", "达到批次抓取次数上限")
                self.change_batch(conn, batch_id, "needs_review", "达到抓取次数上限，仍有未完成目标")
                return False
            if not any(t["color"] in reliable for t in pending):
                wait_for_evidence("未可靠检出待抓目标")
                return False
            progress(0)
            return True

    def record_recheck(self, batch_id, target_id, scan_id, *, reason="target requires recheck"):
        with self.connection(write=True) as conn:
            row = conn.execute("SELECT t.*,b.state AS batch_state FROM targets t JOIN batches b USING(batch_id) "
                               "WHERE t.batch_id=? AND t.target_id=?", (batch_id, target_id)).fetchone()
            scan = conn.execute("SELECT status FROM scans WHERE batch_id=? AND scan_id=?", (batch_id, scan_id)).fetchone()
            if (row is None or row["batch_state"] != "running" or row["state"] != "pending"
                    or row["recheck_count"] != 0 or scan is None or scan[0] != "OK"):
                raise ValueError("target recheck not allowed")
            conn.execute("UPDATE targets SET recheck_count=1,scan_id=?,reason=? WHERE target_id=?",
                         (scan_id, reason, target_id))
            self.event(conn, batch_id, "pending", reason + "; queued for recheck",
                       target_id=target_id, scan_id=scan_id)
            conn.execute("UPDATE batches SET revision=revision+1,updated_at=? WHERE batch_id=?", (utc_now(), batch_id))

    def skip_target(self, batch_id, target_id, reason, *, scan_id=None):
        if not reason.strip():
            raise ValueError("skip requires reason")
        with self.connection(write=True) as conn:
            row = conn.execute("SELECT t.*,b.state AS batch_state FROM targets t JOIN batches b USING(batch_id) "
                               "WHERE t.batch_id=? AND t.target_id=?", (batch_id, target_id)).fetchone()
            if row is None or row["batch_state"] != "running" or row["state"] != "pending" or row["recheck_count"] != 1:
                raise ValueError("normal skip requires one completed recheck")
            if scan_id is not None:
                scan = conn.execute("SELECT status FROM scans WHERE scan_id=? AND batch_id=?", (scan_id,batch_id)).fetchone()
                if scan is None or scan[0] != "OK":
                    raise ValueError("skip evidence must be an archived scan in this batch")
            scan_id = scan_id or row["scan_id"]
            conn.execute("UPDATE targets SET state='skipped',reason=?,scan_id=? WHERE target_id=?", (reason,scan_id,target_id))
            self.event(conn, batch_id, "skipped", reason, target_id=target_id, scan_id=scan_id)
            conn.execute("UPDATE batches SET revision=revision+1,updated_at=? WHERE batch_id=?", (utc_now(), batch_id))

    def finish_batch(self, batch_id):
        with self.connection(write=True) as conn:
            if conn.execute("SELECT 1 FROM motions WHERE batch_id=? AND submission!='terminal'", (batch_id,)).fetchone():
                raise ValueError("action unresolved")
            if conn.execute("SELECT 1 FROM scans WHERE batch_id=? AND status IS NULL", (batch_id,)).fetchone():
                raise ValueError("scan unresolved")
            skipped = conn.execute("SELECT 1 FROM targets WHERE batch_id=? AND state='skipped'", (batch_id,)).fetchone()
            self.change_batch(conn, batch_id, "completed_with_skips" if skipped else "completed", "all expected targets resolved")

    def prepare_motion(self, batch_id, command_id, action, *, target_id=None, scan_id=None, parameters=None, detection_id=None):
        parameters = parameters or {}
        if action not in ("observe", "sort"):
            raise ValueError("invalid motion action")
        if action == "sort":
            point = parameters.get("pick_mm", {})
            if (set(point) != {"x", "y", "z"} or any(type(n) not in (float, int) or not math.isfinite(n) for n in point.values())
                    or parameters.get("bin_id") not in COLORS.values() or not target_id or not scan_id):
                raise ValueError("sort requires finite millimetre point, bin, scan and target")
        with self.connection(write=True) as conn:
            batch = conn.execute("SELECT state FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
            if batch is None or batch[0] != "running":
                raise ValueError("motion requires a running batch")
            now = utc_now()
            if target_id:
                target = conn.execute("SELECT * FROM targets WHERE target_id=? AND batch_id=?", (target_id, batch_id)).fetchone()
                scan = conn.execute("SELECT status FROM scans WHERE scan_id=? AND batch_id=?", (scan_id, batch_id)).fetchone()
                if target is None or target["state"] != "pending" or scan is None or scan[0] != "OK":
                    raise ValueError("target/scan is not ready")
                if parameters.get("bin_id") != COLORS[target["color"]]:
                    raise ValueError("bin does not match target color")
            conn.execute("INSERT INTO motions(command_id,batch_id,target_id,scan_id,action,parameters_json,submission,created_at,updated_at) "
                         "VALUES(?,?,?,?,?,?,'prepared',?,?)",
                         (identifier(command_id), batch_id, target_id, scan_id, action, canonical(parameters), now, now))
            if target_id:
                count = conn.execute("SELECT count(*) FROM grasp_attempts WHERE batch_id=?", (batch_id,)).fetchone()[0]
                total = conn.execute("SELECT count(*) FROM targets WHERE batch_id=?", (batch_id,)).fetchone()[0]
                if count >= max(3, 2 * total):
                    raise ValueError("grasp budget exhausted")
                conn.execute("INSERT INTO grasp_attempts(command_id,batch_id,attempt_no,before_scan_id,detection_id) "
                             "VALUES(?,?,?,?,?)", (command_id, batch_id, count + 1, scan_id, detection_id))
                conn.execute("UPDATE targets SET state='processing',reason='',scan_id=?,command_id=? WHERE target_id=?",
                             (scan_id, command_id, target_id))
                self.event(conn, batch_id, "processing", f"第 {count + 1}/{max(3, 2 * total)} 次抓取", target_id=target_id, scan_id=scan_id, command_id=command_id)
            conn.execute("UPDATE batches SET revision=revision+1,updated_at=? WHERE batch_id=?", (now, batch_id))

    def motion_stage(self, command_id, stage):
        previous = {"sending": "prepared", "submitted": "sending"}.get(stage)
        if previous is None:
            raise ValueError("invalid submission stage")
        with self.connection(write=True) as conn:
            row = conn.execute("SELECT m.*,b.state AS batch_state FROM motions m JOIN batches b USING(batch_id) WHERE command_id=?", (command_id,)).fetchone()
            if row is None or row["submission"] != previous or row["batch_state"] != "running":
                raise ValueError("action submission no longer allowed")
            conn.execute("UPDATE motions SET submission=?,updated_at=? WHERE command_id=?", (stage, utc_now(), command_id))

    def motion_result(self, command_id, state, *, reason="", phase="", error_code=""):
        if state not in ("completed", "failed", "unknown") or (state != "completed" and not reason.strip()):
            raise ValueError("invalid motion result")
        with self.connection(write=True) as conn:
            row = conn.execute("SELECT * FROM motions WHERE command_id=?", (command_id,)).fetchone()
            if row is None or row["submission"] == "prepared":
                raise ValueError("action not sent")
            if row["submission"] == "terminal":
                if (row["state"], row["reason"], row["phase"], row["error_code"]) != (state, reason, phase, error_code):
                    raise ValueError("conflicting terminal result requires human review")
                return
            conn.execute("UPDATE motions SET submission='terminal',state=?,reason=?,phase=?,error_code=?,updated_at=? WHERE command_id=?",
                         (state, reason, phase, error_code, utc_now(), command_id))
            batch = conn.execute("SELECT * FROM batches WHERE batch_id=?", (row["batch_id"],)).fetchone()
            if row["target_id"]:
                verdict, target_state, note = state, state, reason
                if state == "completed":
                    if batch["state"] == "running":
                        verdict, target_state, note = "checking", "processing", "动作结束，等待视觉复核"
                    else:
                        verdict, target_state, note = "unknown", "unknown", "动作结束，未进行视觉复核"
                conn.execute("UPDATE grasp_attempts SET verification=?,ended_at=? WHERE command_id=?",
                             (verdict, None if verdict == "checking" else utc_now(), command_id))
                conn.execute("UPDATE targets SET state=?,reason=? WHERE target_id=?", (target_state, note, row["target_id"]))
                self.event(conn, row["batch_id"], target_state, note, target_id=row["target_id"],
                           scan_id=row["scan_id"], command_id=command_id)
            if state in ("failed", "unknown") and batch["state"] in ("running", "stopping"):
                self.change_batch(conn, row["batch_id"], "needs_review", reason)
            elif batch["state"] == "stopping":
                self.skip_pending(conn, row["batch_id"], "stopped before action submission")
                self.change_batch(conn, row["batch_id"], "stopped", "current action ended; stopped")
            else:
                conn.execute("UPDATE batches SET revision=revision+1,updated_at=?,has_anomaly=max(has_anomaly,?) WHERE batch_id=?",
                             (utc_now(), int(state in ("failed", "unknown")), row["batch_id"]))

    def motion_feedback(self, command_id, state, phase):
        phases = {"approaching": "接近目标", "gripping": "夹取", "lifting": "抬升",
                  "transferring": "转移", "releasing": "释放", "returning_to_observe": "返回观察位"}
        if state not in ("accepted", "running") or (phase and phase not in phases):
            raise ValueError("invalid motion feedback")
        with self.connection(write=True) as conn:
            row = conn.execute("SELECT * FROM motions WHERE command_id=?", (command_id,)).fetchone()
            if row is None or row["submission"] not in ("sending", "submitted"):
                raise ValueError("feedback requires a sent nonterminal action")
            if row["state"] == "running" and state == "accepted":
                return  # Delayed acknowledgment must not regress running feedback.
            if row["phase"] and (not phase or list(phases).index(phase) <= list(phases).index(row["phase"])):
                return
            now = utc_now()
            if row["target_id"] and phase:
                self.event(conn, row["batch_id"], "processing", phases[phase], target_id=row["target_id"],
                           scan_id=row["scan_id"], command_id=command_id, phase="executing", occurred_at=now)
            conn.execute("UPDATE motions SET state=?,phase=?,updated_at=? WHERE command_id=?", (state, phase, now, command_id))
            conn.execute("UPDATE batches SET revision=revision+1,updated_at=? WHERE batch_id=?", (now, row["batch_id"]))

    def recover(self):
        """Called once by coordinator startup; no dispatch or device calls."""
        with self.connection(write=True) as conn:
            conn.execute("UPDATE control_sessions SET active=0,controller=0 WHERE active=1")
            for batch in conn.execute("SELECT * FROM batches WHERE state IN ('running','stopping','needs_review')").fetchall():
                batch_id = batch["batch_id"]
                for motion in conn.execute("SELECT * FROM motions WHERE batch_id=? AND submission!='terminal'", (batch_id,)).fetchall():
                    sent = motion["submission"] != "prepared"
                    reason = "restart: submission outcome unknown" if sent else "restart: action never sent"
                    conn.execute("UPDATE motions SET submission='terminal',state=?,reason=?,error_code='restart',updated_at=? WHERE command_id=?",
                                 ("unknown" if sent else "failed", reason, utc_now(), motion["command_id"]))
                    if motion["target_id"]:
                        conn.execute("UPDATE grasp_attempts SET verification=?,ended_at=? WHERE command_id=?",
                                     ("unknown" if sent else "cancelled", utc_now(), motion["command_id"]))
                        state = "unknown" if sent else "skipped"
                        conn.execute("UPDATE targets SET state=?,reason=? WHERE target_id=? AND state='processing'", (state, reason, motion["target_id"]))
                        self.event(conn, batch_id, state, reason, target_id=motion["target_id"], command_id=motion["command_id"], scan_id=motion["scan_id"])
                if batch["state"] == "needs_review":
                    continue  # Preserve the machine verdict across operator restarts.
                self.skip_pending(conn, batch_id, "restart: remaining target never sent")
                self.change_batch(conn, batch_id, "needs_review", "coordinator restarted; inspect before closing")
