"""Coordinator-only device maintenance. No batch outcome is changed by recovery."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from time import monotonic_ns

from .backend_contracts import utc_now


class DeviceRecovery:
    def __init__(self, control):
        self.control = control
        self.ticket = None
        self.path = Path(control.store.path).with_name('device-events.sqlite')
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('CREATE TABLE IF NOT EXISTS device_events ('
                       'at TEXT, kind TEXT, details TEXT, request_id TEXT UNIQUE)')

    def log(self, kind, details, request_id=None):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('INSERT INTO device_events VALUES(?,?,?,?)',
                       (utc_now(), kind, json.dumps(details, ensure_ascii=False), request_id))

    def run(self, req):
        control = self.control
        probe = control.probe
        scheduler = probe.scheduler
        if not scheduler._worker.acquire(blocking=False):
            raise ValueError('任务仍在执行')
        try:
            with control.lock:
                if scheduler.fault or control.store.faulted or probe.mode != 'real':
                    raise ValueError('协调器不可用，请检查服务')
                with control.store.connection() as db:
                    if not control._owns(db, req.session_id):
                        raise ValueError('请先取得控制权')
                    if (db.execute("SELECT 1 FROM batches WHERE state IN ('running','stopping','needs_review')").fetchone()
                            or db.execute("SELECT 1 FROM motions WHERE submission!='terminal'").fetchone()):
                        raise ValueError('请先结束批次并完成人工核对')
                    last = db.execute('SELECT batch_id FROM batches ORDER BY rowid DESC LIMIT 1').fetchone()
                    last_motion = db.execute('SELECT error_code FROM motions ORDER BY rowid DESC LIMIT 1').fetchone()
                client = probe.transport.client
                if req.action not in ('inspect', 'recover') or not req.request_id:
                    raise ValueError('无效设备请求')
                if req.action == 'recover':
                    if self.ticket != (req.session_id, req.review_note) or not req.review_note:
                        raise ValueError('请先重新检测设备')
                    if client._motion_review_required and (not last_motion or last_motion[0] not in
                            ('device_readback', 'device_communication')):
                        raise ValueError('动作结果无法核实，请现场检查并重启服务')
                self.ticket = None
                if not 0 <= monotonic_ns() - int(req.batch_id) < 4_000_000_000:
                    raise ValueError('请求已过期')
                self.log(req.action, dict(session=req.session_id, batch=last[0] if last else None,
                                          inspection=req.review_note), req.request_id)
                session = req.session_id
                req.session_id = probe.motion_sha256
                try:
                    result = probe.client._call(probe.device_client, req, 13)
                    if result.request_id != req.request_id:
                        raise ValueError('响应不匹配')
                    self.log('result', dict(request=req.request_id, ok=result.accepted, reason=result.reason))
                except Exception:
                    scheduler.fault = 'device recovery outcome unknown'
                    raise
                if result.accepted:
                    if req.action == 'inspect':
                        self.ticket = (session, req.request_id)
                    else:
                        client._motion_review_required = False
                return result
        finally:
            scheduler._worker.release()
