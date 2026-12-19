"""Serial batch scheduler; device calls run outside the control/storage lock."""

from dataclasses import asdict
import json
from threading import Lock
from uuid import uuid4

from .backend_contracts import COLORS
from .contracts import MotionCommand, MotionStatus
from .localization import CalibrationError, LocalizationError
from .scan_safety import validate_capture_evidence
from .storage import Queries


class BatchCoordinator:
    """One worker, the existing control lock, and the existing unique Store.

    Transport.motion accepts submitted/feedback/result callbacks, then returns
    its terminal result. Results may arrive before submission acknowledgment.
    No callback or timeout may cause a second device submission.
    """

    def __init__(
        self,
        control,
        transport,
        localizer,
        image_root,
        *,
        config_sha256,
        model_version,
        adoption_threshold,
        require_capture_proof=False,
    ):
        if not 0 <= adoption_threshold <= 1:
            raise ValueError("adoption threshold must be in [0,1]")
        self.control, self.store = control, control.store
        self.transport, self.localizer = transport, localizer
        self.image_root = image_root
        self.config_sha256, self.model_version = config_sha256, model_version
        self.threshold = adoption_threshold
        self.require_capture_proof = require_capture_proof
        self.queries = Queries(self.store.path)
        self._worker = Lock()
        self.fault = ""

    def request_shutdown(self):
        """Block new work; retain unresolved device state for recovery."""
        with self.control.lock, self.store.connection(write=True) as conn:
            batch = conn.execute(
                "SELECT * FROM batches WHERE state IN ('running','stopping')"
            ).fetchone()
            if batch:
                self.control._stop(conn, batch, "coordinator shutting down")

    def _running(self, batch_id):
        self.control.tick()
        batch = self.queries.batch(batch_id)
        return bool(batch and batch["state"] == "running" and not self.fault)

    def _review(self, batch_id, reason):
        with self.control.lock, self.store.connection(write=True) as conn:
            row = conn.execute(
                "SELECT state FROM batches WHERE batch_id=?", (batch_id,)
            ).fetchone()
            if row and row[0] in ("running", "stopping"):
                self.store.change_batch(conn, batch_id, "needs_review", reason)

    def step(self):
        """Archive one fresh frame and dispatch at most one sort per call."""
        if self.fault or not self._worker.acquire(blocking=False):
            return False
        batch_id = None
        try:
            with self.control.lock:
                self.control.tick()
                batch = self.queries.current()
                if not batch or batch["state"] != "running":
                    return False
                batch_id = batch["batch_id"]
                self.store.set_phase(batch_id, "observing")
            observe_command_id = uuid4().hex
            if not self._motion(batch_id, MotionCommand(observe_command_id, "observe")):
                return True
            with self.control.lock:
                if not self._running(batch_id):
                    return True
                self.store.set_phase(batch_id, "recognizing")
                scan_id = uuid4().hex
                self.store.reserve_scan(batch_id, scan_id)
            try:
                options = {"observe_command_id": observe_command_id} if self.require_capture_proof else {}
                response = self.transport.scan(batch_id, scan_id, **options)
            except Exception as error:
                with self.control.lock:
                    # Communication has no Scan status. Leave the reserved scan
                    # unresolved and record a batch-level review reason.
                    self._review(batch_id, "scan communication failed: " + str(error))
                return True
            if not isinstance(response, dict):
                response = asdict(response)
            response = json.loads(json.dumps(response, allow_nan=False))
            verification = response.pop("_capture_verification", None)
            with self.control.lock:
                if not self.store.archive_scan(
                    batch_id, scan_id, response, self.image_root,
                    evidence_check=(lambda metadata: validate_capture_evidence(metadata, verification))
                    if self.require_capture_proof else None,
                ):
                    return True
                if not self._running(batch_id):
                    return True  # Preserve late evidence without dispatching.
                with self.store.connection() as conn:
                    metadata = json.loads(
                        conn.execute(
                            "SELECT metadata_json FROM scans WHERE scan_id=?",
                            (scan_id,),
                        ).fetchone()[0]
                    )
                if (
                    metadata.get("config_sha256") != self.config_sha256
                    or metadata.get("model_version") != self.model_version
                    or metadata.get("calibration_version")
                    != self.localizer.calibration.version
                    or metadata.get("image_space")
                    != self.localizer.calibration.image_space
                ):
                    self._review(
                        batch_id, "scan does not match the configured model/calibration"
                    )
                    return True
                reliable, weak = {}, set()
                for detection in response["detections"]:
                    color = detection["color"]
                    if color not in batch["expected_colors"]:
                        continue
                    if detection["score"] < self.threshold:
                        weak.add(color)
                    elif color in reliable:
                        self._review(batch_id, "multiple reliable candidates of the expected color: " + color)
                        return True
                    else:
                        reliable[color] = detection
                if not self.store.assess_frame(batch, scan_id, reliable, weak):
                    return True
                self.store.set_phase(batch_id, "locating")
                candidates = []
                for target in batch["targets"]:
                    color = target["color"]
                    if target["state"] != "pending" or color not in reliable:
                        continue
                    detection = reliable[color]
                    try:
                        point = self.localizer.localize(detection["bbox_px"], response["image_space"])
                    except CalibrationError as error:
                        self._review(batch_id, "calibration error: " + str(error))
                        return True
                    except LocalizationError:
                        continue
                    candidates.append((point.y, -detection["score"], color, point, target["target_id"]))
                if not candidates:
                    self._review(batch_id, "当前可见目标均无法安全定位")
                    return True
                _, _, color, point, target_id = min(candidates)
                self.store.set_phase(batch_id, "executing")
            command = MotionCommand(uuid4().hex, "sort", point, COLORS[color])
            self._motion(batch_id, command, target_id=target_id, scan_id=scan_id,
                         detection_id=reliable[color]["detection_id"])
            return True
        except Exception as error:
            # A storage/commit failure must stop the worker even if no review can
            # be persisted. Restart recovery handles unresolved commands.
            self.fault = f"{type(error).__name__}: {error}"
            if batch_id and not self.store.faulted:
                self._review(batch_id, "coordinator halted: " + self.fault)
            return False
        finally:
            self._worker.release()

    def _motion(self, batch_id, command, *, target_id=None, scan_id=None, detection_id=None):
        with self.control.lock:
            if not self._running(batch_id):
                return False
            parameters = (
                {"pick_mm": asdict(command.pick_mm), "bin_id": command.bin_id}
                if command.pick_mm
                else {}
            )
            self.store.prepare_motion(
                batch_id,
                command.command_id,
                command.action,
                target_id=target_id,
                scan_id=scan_id,
                parameters=parameters,
                detection_id=detection_id,
            )
            self.store.motion_stage(command.command_id, "sending")

        def submitted():
            with self.control.lock:
                with self.store.connection() as conn:
                    row = conn.execute(
                        "SELECT m.submission,b.state FROM motions m JOIN batches b USING(batch_id) WHERE command_id=?",
                        (command.command_id,),
                    ).fetchone()
                if row[0] == "sending" and row[1] == "running":
                    self.store.motion_stage(command.command_id, "submitted")

        def feedback(status):
            if status.command_id != command.command_id:
                raise ValueError("uncorrelated motion feedback")
            with self.control.lock:
                with self.store.connection() as conn:
                    stage = conn.execute(
                        "SELECT submission FROM motions WHERE command_id=?",
                        (command.command_id,),
                    ).fetchone()[0]
                if stage != "terminal":
                    self.store.motion_feedback(
                        command.command_id, status.state, status.phase
                    )

        def result(status):
            if (
                not isinstance(status, MotionStatus)
                or status.command_id != command.command_id
                or status.state not in ("completed", "failed", "unknown")
                or (status.state != "completed" and not status.reason.strip())
            ):
                status = MotionStatus(
                    command.command_id,
                    "unknown",
                    reason="invalid or uncorrelated terminal response",
                )
            with self.control.lock:
                self.store.motion_result(
                    command.command_id,
                    status.state,
                    reason=status.reason,
                    phase=status.phase,
                    error_code=status.error_code,
                )
            return status

        try:
            status = self.transport.motion(
                command, submitted=submitted, feedback=feedback, result=result
            )
        except Exception as error:
            if self.store.faulted:
                raise
            status = MotionStatus(
                command.command_id,
                "unknown",
                reason="motion transport failed: " + str(error),
            )
        terminal = result(status)
        with self.control.lock:
            return terminal.state == "completed" and self._running(batch_id)
