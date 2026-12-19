"""Coordinator-side session/control decisions. No hardware imports or dispatch.

The real coordinator calls these methods and uses committed batches to schedule.
The Web process accesses these decisions through the ROS gateway, never directly
opens a writer. Device checks are injected non-motion probes with finite freshness.
"""

from datetime import datetime, timedelta
import json
import sqlite3
from threading import RLock
import time
from uuid import uuid4

from .backend_contracts import (
    BackendError, DEVICES, OPEN_STATES, canonical, identifier, timestamp,
    unavailable_readiness, utc_now,
)


class CoordinatorControl:
    def __init__(self, store, *, probe=None, lease_seconds=10.0, heartbeat_interval_ms=2000,
                 probe_max_age=5.0, monotonic=time.monotonic, wall_clock=utc_now):
        if heartbeat_interval_ms <= 0 or lease_seconds <= heartbeat_interval_ms / 1000 or probe_max_age <= 0:
            raise ValueError("lease must exceed heartbeat interval; probe age must be positive")
        self.store = store
        self.probe = probe or (lambda: unavailable_readiness("no verified device adapters configured"))
        self.lease_seconds, self.heartbeat_interval_ms = lease_seconds, heartbeat_interval_ms
        self.probe_max_age, self.monotonic, self.wall_clock = probe_max_age, monotonic, wall_clock
        self.lock = RLock()
        self.deadlines = {}
        self.epoch = uuid4().hex
        self.store.recover()

    def _expire(self, conn):
        now = self.monotonic()
        for sid, deadline in list(self.deadlines.items()):
            if now < deadline:
                continue
            active = conn.execute("SELECT 1 FROM control_sessions WHERE session_id=? AND active=1 AND controller=1", (sid,)).fetchone()
            if not active:
                self.deadlines.pop(sid, None)
                continue
            conn.execute("UPDATE control_sessions SET controller=0,active=0,released_at=? WHERE session_id=?",
                         (self.wall_clock(), sid))
            batch = conn.execute("SELECT * FROM batches WHERE session_id=? AND state IN ('running','stopping')", (sid,)).fetchone()
            if batch:
                self._stop(conn, batch, "controller heartbeat expired")
            self.deadlines.pop(sid, None)
        for row in conn.execute("SELECT session_id FROM control_sessions WHERE controller=1 AND active=1").fetchall():
            if self.deadlines.get(row[0], float('-inf')) <= now:
                conn.execute("UPDATE control_sessions SET controller=0,active=0 WHERE session_id=?", (row[0],))

    def tick(self):
        with self.lock, self.store.connection(write=True) as conn:
            self._expire(conn)

    def _owns(self, conn, sid):
        row = conn.execute("SELECT * FROM control_sessions WHERE session_id=?", (sid,)).fetchone()
        return bool(row and row["epoch"] == self.epoch and row["active"] and row["controller"]
                    and self.deadlines.get(sid, float('-inf')) > self.monotonic())

    def session(self, action, session_id):
        identifier(session_id)
        if action not in ("query", "claim", "release"):
            raise ValueError("invalid session action")
        with self.lock, self.store.connection(write=True) as conn:
            self._expire(conn)
            row = conn.execute("SELECT * FROM control_sessions WHERE session_id=?", (session_id,)).fetchone()
            # Query registers a server-issued reader identity but never claims or
            # revives a controller lease. Revoked ids require a new page identity.
            if row is None:
                conn.execute("INSERT INTO control_sessions(session_id,epoch,active,created_at) VALUES(?,?,1,?)",
                             (session_id, self.epoch, self.wall_clock()))
                row = conn.execute("SELECT * FROM control_sessions WHERE session_id=?", (session_id,)).fetchone()
            accepted, reason = True, ""
            live = row["epoch"] == self.epoch and bool(row["active"])
            if action == "claim":
                other = conn.execute("SELECT 1 FROM control_sessions WHERE controller=1 AND active=1 AND session_id!=?", (session_id,)).fetchone()
                batch = conn.execute("SELECT * FROM batches WHERE state IN ('running','stopping')").fetchone()
                if not live:
                    accepted, reason = False, "page identity expired; request a new page identity"
                elif self._owns(conn, session_id):
                    pass  # Repeated claim does not renew the lease.
                elif other or batch:
                    accepted, reason = False, "controller or active batch already exists"
                else:
                    conn.execute("UPDATE control_sessions SET controller=1,heartbeat_at=? WHERE session_id=?", (self.wall_clock(), session_id))
                    self.deadlines[session_id] = self.monotonic() + self.lease_seconds
            elif action == "release":
                if not self._owns(conn, session_id):
                    accepted, reason = False, "page does not own control"
                elif conn.execute("SELECT 1 FROM batches WHERE state IN ('running','stopping')").fetchone():
                    accepted, reason = False, "stop the active batch before releasing control"
                else:
                    conn.execute("UPDATE control_sessions SET controller=0,released_at=? WHERE session_id=?", (self.wall_clock(), session_id))
                    self.deadlines.pop(session_id, None)
            owns = self._owns(conn, session_id)
            remaining = max(0.0, self.deadlines.get(session_id, 0) - self.monotonic()) if owns else 0
            expires = (datetime.fromisoformat(self.wall_clock()) + timedelta(seconds=remaining)).isoformat() if owns else ""
            return {"accepted": accepted, "session_id": session_id, "role": "controller" if owns else "reader",
                    "expires_at": expires, "heartbeat_interval_ms": self.heartbeat_interval_ms, "reason": reason}

    def heartbeat(self, batch_id, session_id):
        with self.lock, self.store.connection(write=True) as conn:
            self._expire(conn)
            batch = conn.execute("SELECT * FROM batches WHERE state IN ('running','stopping','needs_review')").fetchone()
            if not self._owns(conn, session_id):
                return {"accepted": False, "reason": "page does not own a live lease"}
            if (batch is not None and batch_id != batch["batch_id"]) or (batch is None and batch_id):
                return {"accepted": False, "reason": "heartbeat batch does not match current batch"}
            self.deadlines[session_id] = self.monotonic() + self.lease_seconds
            conn.execute("UPDATE control_sessions SET heartbeat_at=? WHERE session_id=?", (self.wall_clock(), session_id))
            return {"accepted": True, "reason": ""}

    def readiness(self):
        if self.store.faulted:
            return unavailable_readiness("storage fault; restart and inspection required")
        try:
            raw = self.probe()
            now = datetime.fromisoformat(self.wall_clock())
            indexed = {d["id"]: d for d in raw["devices"]}
            if set(indexed) != set(DEVICES) or len(raw["devices"]) != 5:
                raise ValueError("five device checks required")
            result = {"checked_at": timestamp(raw["checked_at"]), "devices": [],
                      "placement_instructions": list(raw["placement_instructions"])}
            for name in DEVICES:
                check = indexed[name]
                when = timestamp(check["checked_at"]) if check.get("checked_at") else None
                age = (now - datetime.fromisoformat(when)).total_seconds() if when else float('inf')
                valid = type(check["ready"]) is bool and check["ready"] and 0 <= age <= self.probe_max_age
                result["devices"].append({"id": name, "ready": bool(valid), "checked_at": when,
                                          "reason": check["reason"] if valid else (check["reason"] or "check absent or expired")})
            with self.store.connection() as conn:
                open_batch = conn.execute("SELECT 1 FROM batches WHERE state IN ('running','stopping','needs_review')").fetchone()
            result["ready"] = (raw["ready"] is True and all(d["ready"] for d in result["devices"])
                               and bool(result["placement_instructions"]) and not open_batch)
            return result
        except (KeyError, TypeError, ValueError, OSError, sqlite3.Error):
            return unavailable_readiness("device evidence unavailable or invalid")

    @staticmethod
    def _stop(conn, batch, reason):
        from .storage import Store
        motion = conn.execute("SELECT * FROM motions WHERE batch_id=? AND submission!='terminal'", (batch["batch_id"],)).fetchone()
        if motion and motion["submission"] == "prepared":
            conn.execute("UPDATE motions SET submission='terminal',state='failed',reason=?,updated_at=? WHERE command_id=?",
                         ("stopped before submission", utc_now(), motion["command_id"]))
            if motion["target_id"]:
                conn.execute("UPDATE grasp_attempts SET verification='cancelled',ended_at=? WHERE command_id=?",
                             (utc_now(), motion["command_id"]))
                conn.execute("UPDATE targets SET state='skipped',reason='stopped before submission' WHERE target_id=?", (motion["target_id"],))
                Store.event(conn, batch["batch_id"], "skipped", "stopped before submission", target_id=motion["target_id"], command_id=motion["command_id"], scan_id=motion["scan_id"])
            motion = None
        if motion and motion["submission"] == "sending":
            # A pending transport acknowledgment cannot prove the equipment state.
            Store.change_batch(conn, batch["batch_id"], "needs_review", reason + "; action submission uncertain")
        elif motion:
            Store.change_batch(conn, batch["batch_id"], "stopping", reason)
        else:
            Store.skip_pending(conn, batch["batch_id"], reason)
            Store.change_batch(conn, batch["batch_id"], "stopped", reason)

    @staticmethod
    def _existing(conn, request):
        old = conn.execute("SELECT * FROM control_requests WHERE request_id=?", (request.request_id,)).fetchone()
        if old:
            if old["session_id"] != request.session_id:
                raise BackendError("forbidden", "request belongs to another page", 403, request.request_id)
            if old["payload_json"] != canonical(request.payload()):
                raise BackendError("request_conflict", "request_id already has different parameters", 409, request.request_id)
            return json.loads(old["result_json"])
        return None

    def control(self, request, *, resolve=False):
        # Probe outside the write transaction. Admission is rechecked with current
        # batch, session and persisted request under the same serialized lock.
        with self.lock:
            ready = self.readiness() if request.action == "start" and not resolve else None
            with self.store.connection(write=True) as conn:
                self._expire(conn)
                existing = self._existing(conn, request)
                if existing:
                    return existing
                session = conn.execute("SELECT 1 FROM control_sessions WHERE session_id=?", (request.session_id,)).fetchone()
                if session is None:
                    raise BackendError("forbidden", "unknown page identity", 403, request.request_id)
                reason, batch_id, state = "", request.batch_id, ""
                batch = conn.execute("SELECT * FROM batches WHERE state IN ('running','stopping','needs_review')").fetchone()
                if resolve:
                    reason = "explicitly resolved before acceptance; late request permanently blocked"
                elif not self._owns(conn, request.session_id):
                    reason = "page does not own a live controller lease"
                elif request.action == "start":
                    if batch:
                        reason = "unfinished batch exists"
                    elif not ready["ready"]:
                        reason = "device, placement or storage readiness not established"
                    else:
                        batch_id, state, now = uuid4().hex, "running", self.wall_clock()
                        conn.execute("INSERT INTO batches(batch_id,session_id,expected_colors,state,phase,started_at,updated_at) "
                                     "VALUES(?,?,?,'running','observing',?,?)", (batch_id, request.session_id, canonical(request.expected_colors), now, now))
                        for color in request.expected_colors:
                            conn.execute("INSERT INTO targets(target_id,batch_id,color,state) VALUES(?,?,?,'pending')", (uuid4().hex, batch_id, color))
                        self.store.event(conn, batch_id, state, "batch created; placement requires separate field verification", phase="observing", occurred_at=now)
                elif batch is None or batch["batch_id"] != request.batch_id:
                    reason = "specified batch is not the unfinished batch"
                elif request.action == "stop" and batch["state"] in ("running", "stopping"):
                    self._stop(conn, batch, "operator requested stop")
                    state = conn.execute("SELECT state FROM batches WHERE batch_id=?", (batch_id,)).fetchone()[0]
                elif request.action == "close_review" and batch["state"] == "needs_review":
                    unresolved = conn.execute("SELECT 1 FROM motions WHERE batch_id=? AND submission!='terminal'", (batch_id,)).fetchone()
                    if unresolved:
                        reason = "action outcome must be marked unknown or terminal before closing"
                    else:
                        self.store.skip_pending(conn, batch_id, "human review closed batch")
                        self.store.change_batch(conn, batch_id, "stopped", "human inspection completed", review_note=request.review_note)
                        state = "stopped"
                else:
                    reason = "action invalid for this batch state"
                accepted = not reason
                result = {"accepted": accepted, "request_id": request.request_id, "batch_id": batch_id,
                          "state": state, "reason": reason}
                linked = conn.execute("SELECT batch_id FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
                conn.execute("INSERT INTO control_requests VALUES(?,?,?,?,?,?,?,?)",
                             (request.request_id, request.session_id, request.action, canonical(request.payload()),
                              "accepted" if accepted else "rejected", canonical(result), batch_id if linked else None, self.wall_clock()))
                return result

    def request_status(self, request_id, session_id):
        identifier(request_id)
        with self.lock, self.store.connection() as conn:
            row = conn.execute("SELECT * FROM control_requests WHERE request_id=?", (request_id,)).fetchone()
            if row is None:
                return {"request_id": request_id, "resolution": "not_found", "result": None}
            if row["session_id"] != session_id:
                raise BackendError("forbidden", "request belongs to another page", 403, request_id)
            return {"request_id": request_id, "resolution": row["resolution"], "result": json.loads(row["result_json"])}

    def close(self):
        """Runtime owns shutdown; leases are deliberately not renewed or released here."""
