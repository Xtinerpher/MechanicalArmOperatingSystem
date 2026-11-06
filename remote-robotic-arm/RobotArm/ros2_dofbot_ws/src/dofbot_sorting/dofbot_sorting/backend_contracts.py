"""Issue #26 contracts; deliberately independent of HTTP, ROS and devices."""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import re

COLORS = {"red": "harmful", "green": "kitchen", "blue": "recyclable", "yellow": "other"}
BATCH_STATES = ("running", "stopping", "completed", "completed_with_skips", "stopped", "needs_review")
OPEN_STATES = ("running", "stopping", "needs_review")
TARGET_STATES = ("pending", "processing", "completed", "failed", "skipped", "unknown")
PHASES = ("observing", "recognizing", "locating", "executing")
DEVICES = ("camera", "inference", "arm", "calibration", "storage")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
MAX_SAFE_INTEGER = 2**53 - 1


def identifier(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError("identifier must be 1-128 ASCII letters/digits/_.-, starting alphanumeric")
    return value


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def timestamp(value):
    if not isinstance(value, str) or not value:
        raise ValueError("timestamp must be a nonempty string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


class BackendError(Exception):
    """A public error without filesystem paths, page credentials or SQL details."""

    def __init__(self, code, reason, status=503, request_id=None):
        super().__init__(reason)
        self.code, self.reason, self.status, self.request_id = code, reason, status, request_id


@dataclass(frozen=True)
class Control:
    request_id: str
    session_id: str
    action: str
    expected_colors: tuple = ()
    batch_id: str = ""
    review_note: str = ""

    def __post_init__(self):
        identifier(self.request_id)
        identifier(self.session_id)
        if self.action not in ("start", "stop", "close_review"):
            raise ValueError("unsupported control action")
        if not isinstance(self.review_note, str) or len(self.review_note) > 500:
            raise ValueError("review_note must be at most 500 characters")
        colors = tuple(self.expected_colors)
        if self.action == "start":
            if not 1 <= len(colors) <= 4 or len(set(colors)) != len(colors) or not set(colors) <= COLORS.keys():
                raise ValueError("expected_colors must contain one to four different colors")
            if self.batch_id or self.review_note:
                raise ValueError("start does not accept batch_id or review_note")
        else:
            identifier(self.batch_id)
            if colors or (self.action == "stop" and self.review_note):
                raise ValueError("unexpected control fields")
            if self.action == "close_review" and not self.review_note.strip():
                raise ValueError("close_review requires a review note")
        object.__setattr__(self, "expected_colors", tuple(sorted(colors)))
        object.__setattr__(self, "review_note", self.review_note.strip())

    def payload(self):
        return asdict(self)


def unavailable_readiness(reason="coordinator unavailable"):
    return {"ready": False, "checked_at": None,
            "devices": [{"id": name, "ready": False, "checked_at": None, "reason": reason}
                        for name in DEVICES], "placement_instructions": []}
