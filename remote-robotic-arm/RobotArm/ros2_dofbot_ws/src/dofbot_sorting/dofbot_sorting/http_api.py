"""HTTP/query boundary. Writes only go through the injected coordinator gateway."""

from contextlib import asynccontextmanager
import hashlib
import hmac
from pathlib import Path
import secrets
import sqlite3
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfoNotFoundError

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException

from .backend_contracts import BackendError, Control, identifier, unavailable_readiness
from .archives import ImageFiles


class DeviceBody(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    action: Literal['inspect', 'recover']
    ticket: str = Field(max_length=64)
    confirmed: bool


class ControlBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request_id: str = Field(min_length=1, max_length=128)
    session_id: str = Field(min_length=1, max_length=128)
    action: Literal["start", "stop", "close_review"]
    expected_colors: list[str] = Field(default_factory=list, max_length=4)
    batch_id: str = ""
    review_note: str = Field(default="", max_length=500)

    def control(self):
        return Control(**self.model_dump())


class HeartbeatBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    batch_id: str = ""
    session_id: str


class PageTokens:
    """HMAC credentials survive Web restart when the deployment key is retained."""

    def __init__(self, secret=None):
        if secret is not None and (not isinstance(secret, bytes) or len(secret) < 32):
            raise ValueError("page signing key must contain at least 32 bytes")
        self.secret = secret if secret is not None else secrets.token_bytes(32)

    def issue(self):
        session_id = uuid4().hex
        digest = hmac.new(self.secret, session_id.encode(), hashlib.sha256).hexdigest()
        return session_id, session_id + "." + digest

    def verify(self, authorization):
        token = authorization.removeprefix("Bearer ") if authorization.startswith("Bearer ") else ""
        try:
            sid, signature = token.split(".", 1)
            identifier(sid)
        except ValueError:
            raise BackendError("forbidden", "valid page credential required", 403) from None
        expected = hmac.new(self.secret, sid.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise BackendError("forbidden", "page credential expired or invalid", 403)
        return sid


def create_app(queries, gateway, *, image_root, static_root=None, allowed_origins=(), page_secret=None):
    """Factory never initializes a database or substitutes simulated control."""
    tokens = PageTokens(page_secret)
    images = ImageFiles(image_root)
    static = Path(static_root).resolve() if static_root else None
    origins = frozenset(allowed_origins)

    @asynccontextmanager
    async def lifespan(app):
        # ROS owns a separate executor thread; no timer here renews browser leases.
        try:
            gateway.start() if hasattr(gateway, "start") else None
            yield
        finally:
            gateway.close()

    app = FastAPI(title="Dofbot Sorting API", version="1.0.0", lifespan=lifespan)

    @app.middleware("http")
    async def no_cache(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/") or request.url.path == "/console-config.json":
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(BackendError)
    async def backend_error(request, error):
        body = {"code": error.code, "reason": error.reason, "request_id": error.request_id}
        if error.status == 409:
            body["accepted"] = False
        return JSONResponse(body, status_code=error.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        # Pydantic errors may include credentials from input; never echo inputs.
        return JSONResponse({"code": "invalid_request", "reason": "request fields are invalid", "request_id": None}, status_code=422)

    @app.exception_handler(ValueError)
    @app.exception_handler(OverflowError)
    @app.exception_handler(ZoneInfoNotFoundError)
    async def value_error(request, error):
        return JSONResponse({"code": "invalid_request", "reason": "request parameters are invalid", "request_id": None}, status_code=422)

    @app.exception_handler(sqlite3.Error)
    async def storage_error(request, error):
        return JSONResponse({"code": "storage_unavailable", "reason": "database unavailable; control results require reconciliation", "request_id": None}, status_code=503)

    @app.exception_handler(HTTPException)
    async def http_error(request, error):
        return JSONResponse({"code": "http_error", "reason": str(error.detail), "request_id": None}, status_code=error.status_code)

    def page(request, sid=None, *, mutate=False):
        if mutate and request.headers.get("origin") not in origins:
            raise BackendError("forbidden", "same-origin request required", 403)
        actual = tokens.verify(request.headers.get("authorization", ""))
        if sid is not None and sid != actual:
            raise BackendError("forbidden", "session_id does not belong to this page", 403)
        return actual

    @app.get("/api/v1/session")
    def new_page(request: Request):
        # A credential bootstrap, not an implicit claim. Browser JS must keep the
        # token in sessionStorage and use Web Locks for same-origin tab sharing.
        if request.headers.get("authorization"):
            sid = page(request)
            return {"session": gateway.session("query", sid)}
        sid, credential = tokens.issue()
        try:
            session = gateway.session("query", sid)
        except BackendError as error:
            if error.status not in (503, 504):
                raise
            session = {"session_id": sid, "role": "reader", "expires_at": "", "heartbeat_interval_ms": 0}
        return {"session": session, "page_token": credential}

    @app.post("/api/v1/session/{action}")
    def session_action(action: Literal["claim", "release"], request: Request):
        sid = page(request, mutate=True)
        result = gateway.session(action, sid)
        return JSONResponse(result, status_code=200 if result["accepted"] else 409)

    @app.get('/api/v1/device')
    def device_status(request: Request):
        page(request)
        return gateway.device_status()

    @app.post('/api/v1/device')
    def device_control(body: DeviceBody, request: Request):
        sid = page(request, mutate=True)
        if body.action == 'recover' and not (body.confirmed and body.ticket):
            raise BackendError('invalid_request', '需要设备检测与现场确认', 400)
        return gateway.device_control(sid, body.action, body.ticket, uuid4().hex)

    @app.get("/api/v1/snapshot")
    def snapshot(request: Request):
        sid = page(request)
        try:
            readiness = gateway.readiness()
            session = gateway.session("query", sid)
        except BackendError as error:
            if error.status not in (503, 504):
                raise
            readiness = unavailable_readiness()
            session = {"session_id": sid, "role": "reader", "expires_at": "", "heartbeat_interval_ms": 0}
        # Read the nested DB snapshot after session processing, which may have
        # durably stopped a batch on lease expiry. ROS evidence has its own time.
        return {"batch": queries.current(), "readiness": readiness, "session": session}

    @app.get("/api/v1/batches")
    def history(search: str = "", from_date: str = Query("", alias="from"), to: str = "", timezone: str = "Asia/Shanghai",
                state: str = "", anomaly: bool = False, page_index: int = Query(1, alias="page", ge=1, le=100000000),
                page_size: int = Query(20, ge=1, le=50)):
        return queries.history(search=search, from_date=from_date, to_date=to,
                               timezone_name=timezone, state=state, anomaly=anomaly,
                               page=page_index, page_size=page_size)

    @app.get("/api/v1/batch")
    def batch(batch_id: str):
        result = queries.batch(batch_id)
        if result is None:
            raise BackendError("batch_not_found", "specified batch does not exist", 404)
        return result

    def control_call(body, request, *, resolve=False):
        page(request, body.session_id, mutate=True)
        control = body.control()
        try:
            result = gateway.control(control, resolve=resolve)
        except BackendError as error:
            error.request_id = control.request_id
            raise
        except sqlite3.Error:
            raise BackendError("storage_unavailable", "control decision unavailable; reconcile original request", 503, control.request_id) from None
        if result.get("request_id") != control.request_id or type(result.get("accepted")) is not bool:
            raise BackendError("invalid_upstream", "uncorrelated control response; reconcile request", 503, control.request_id)
        if resolve:
            return {"request_id": control.request_id, "resolution": "accepted" if result["accepted"] else "rejected", "result": result}
        return JSONResponse(result, status_code=200 if result["accepted"] else 409)

    @app.post("/api/v1/control")
    def control(body: ControlBody, request: Request):
        return control_call(body, request)

    @app.get("/api/v1/control-requests/{request_id}")
    def control_status(request_id: str, request: Request):
        return gateway.request_status(identifier(request_id), page(request))

    @app.post("/api/v1/control-requests/{request_id}/resolve")
    def resolve(request_id: str, body: ControlBody, request: Request):
        if request_id != body.request_id:
            raise ValueError("request_id mismatch")
        return control_call(body, request, resolve=True)

    @app.post("/api/v1/heartbeat")
    def heartbeat(body: HeartbeatBody, request: Request):
        page(request, body.session_id, mutate=True)
        if body.batch_id:
            identifier(body.batch_id)
        result = gateway.heartbeat(body.batch_id, body.session_id)
        return JSONResponse(result, status_code=200 if result["accepted"] else 409)

    @app.get("/api/v1/camera/preview")
    def camera_preview(request: Request):
        page(request)
        if not hasattr(gateway, "camera_preview"):
            raise BackendError("camera_unavailable", "camera preview is unavailable", 503)
        jpeg, updated = gateway.camera_preview()
        return Response(jpeg, media_type="image/jpeg", headers={"X-Frame-Updated-At": updated})

    @app.get("/api/v1/workbench/motion")
    def workbench_motion(request: Request, batch_id: str):
        page(request)
        identifier(batch_id)
        target = queries.display_target(batch_id)
        if target is None:
            return None
        motion = gateway.current_motion_display() if hasattr(gateway, "current_motion_display") else None
        if motion is None or motion["command_id"] != target["command_id"]:
            return target
        return {**motion, **target, "reason": target["reason"] or motion.get("reason", "")}

    @app.get("/api/v1/images/{scan_id}/{kind}")
    def image(scan_id: str, kind: Literal["original", "annotated"]):
        record = queries.image(scan_id, kind)
        if record is None:
            raise BackendError("image_not_found", "scan image is not recorded", 404)
        return Response(images.load(record, kind), media_type="image/png")

    @app.get("/{path:path}")
    def frontend(path: str):
        if static is None:
            raise BackendError("not_found", "frontend static artifact not configured", 404)
        if path in ("", "monitor", "records"):
            file = static / "index.html"
        elif path == "console-config.json" or path.startswith(("assets/", "voice/")):
            file = (static / path).resolve()
            if not file.is_relative_to(static):
                raise BackendError("not_found", "resource does not exist", 404)
        else:
            raise BackendError("not_found", "resource does not exist", 404)
        if not file.is_file():
            raise BackendError("not_found", "resource does not exist", 404)
        return FileResponse(file, media_type="application/json" if path == "console-config.json" else None)

    return app
