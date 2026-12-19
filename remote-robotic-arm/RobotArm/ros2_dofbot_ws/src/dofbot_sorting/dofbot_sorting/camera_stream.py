"""Own one V4L2 camera, pausing preview while formal scans reopen it."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import struct
import subprocess
from threading import Condition, Event, Thread
from time import monotonic_ns, time_ns
from uuid import uuid4

from .preprocess import rectify_image, validate_image
from .scan_safety import boot_id


_HEADER = struct.Struct("=QIII")
_CAPTURE_TIMEOUT_NS = 10_000_000_000
_MAX_ATTEMPTS = 4


def _remaining(deadline_ns):
    remaining = (deadline_ns - monotonic_ns()) / 1e9
    if remaining <= 0:
        raise TimeoutError("formal capture and post-capture readback timed out")
    return remaining


@dataclass(frozen=True)
class Frame:
    stream_id: str
    sequence: int
    payload: bytes
    received_ns: int
    received_utc_ns: int


class CameraStream:
    def __init__(self, helper, device, pixel_format, raw_size):
        self.pixel_format = pixel_format
        self.raw_size = raw_size
        self.command = [str(helper), device, *map(str, raw_size), pixel_format]
        self.condition = Condition()
        self.stopped = Event()
        self.paused = False
        self.latest = None
        self.process = None
        self.thread = Thread(target=self._run, name="sorting-v4l2", daemon=True)

    def start(self):
        self.thread.start()

    def close(self):
        self.stopped.set()
        with self.condition:
            self._stop_preview()
            self.condition.notify_all()
        self.thread.join(timeout=3)

    def _stop_preview(self):
        if self.process is not None and self.process.poll() is None:
            self.process.kill()

    @contextmanager
    def pause(self, deadline_ns):
        try:
            with self.condition:
                self.paused = True
                self.latest = None
                self._stop_preview()
                while self.process is not None:
                    self.condition.wait(_remaining(deadline_ns))
            _remaining(deadline_ns)
            yield
        finally:
            with self.condition:
                self.paused = False
                self.condition.notify_all()

    def _run(self):
        while not self.stopped.is_set():
            stream_id = uuid4().hex
            process = None
            try:
                with self.condition:
                    self.condition.wait_for(lambda: not self.paused or self.stopped.is_set())
                    if self.stopped.is_set():
                        return
                    process = subprocess.Popen(self.command, stdout=subprocess.PIPE)
                    self.process = process
                with process.stdout as output:
                    while not self.stopped.is_set():
                        packed = output.read(_HEADER.size)
                        if len(packed) != _HEADER.size:
                            break
                        _, _, sequence, size = _HEADER.unpack(packed)
                        if not self._valid_size(size):
                            break
                        payload = output.read(size)
                        if len(payload) != size:
                            break
                        frame = Frame(stream_id, sequence, payload, monotonic_ns(), time_ns())
                        with self.condition:
                            if self.paused:
                                break
                            self.latest = frame
            except OSError:
                pass
            finally:
                if process is not None:
                    if process.poll() is None:
                        process.kill()
                    process.wait()
                with self.condition:
                    self.latest = self.process = None
                    self.condition.notify_all()
            self.stopped.wait(1)

    def _valid_size(self, size):
        return 0 < size <= self.raw_size[0] * self.raw_size[1] * 4

    def fresh(self):
        with self.condition:
            frame = self.latest
            if frame is None or monotonic_ns() - frame.received_ns > 2_000_000_000:
                raise ValueError("camera frame unavailable")
            return frame

    def image(self, frame):
        return self._decode(frame.payload)

    def _decode(self, payload):
        import cv2
        import numpy as np

        width, height = self.raw_size
        data = np.frombuffer(payload, dtype=np.uint8)
        if self.pixel_format == "mjpg":
            image = cv2.imdecode(data, cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
        else:
            image = cv2.cvtColor(data.reshape(height, width, 2), cv2.COLOR_YUV2BGR_YUY2)
        validate_image(image, self.raw_size)
        return image

    def latest_image(self):
        return self.image(self.fresh())

    def capture_frame(self, deadline_ns):
        try:
            result = subprocess.run(
                [*self.command, "--one-frame"], capture_output=True, timeout=_remaining(deadline_ns),
            )
        except subprocess.TimeoutExpired as error:
            raise TimeoutError("formal camera capture timed out") from error
        if result.returncode:
            detail = result.stderr.decode(errors="replace").strip()
            raise OSError(f"formal camera capture failed: {detail or result.returncode}")
        if len(result.stdout) < _HEADER.size:
            raise OSError("camera returned an incomplete frame header")
        _, _, _, size = _HEADER.unpack_from(result.stdout)
        payload = result.stdout[_HEADER.size:]
        if not self._valid_size(size) or len(payload) != size:
            raise OSError("camera did not return exactly one complete frame")
        return self._decode(payload)


# Rectified Task 17 board, 48 px search windows (left, top, vertical line).
# The border can run out of frame; the cross is not a reserved placement area.
_BOARD_LINES = {
    'top_left': (18, 0, False), 'top_right': (520, 0, False),
    'right_top': (592, 60, True), 'right_middle': (592, 165, True),
    'right_bottom': (592, 270, True),
    'cross_h': (233, 232, False), 'cross_v': (280, 200, True),
}
# Separate scale from global variance. Archived clear lines scored >=163,
# versus <=71 after adding Gaussian blur (sigma=1 px). Verify at the site.
BOARD_FOCUS_MIN = 120.0
BOARD_FOCUS_VERSION = 'task17-1.1.0-86-129'


def board_focus(area):
    import cv2
    import numpy as np

    if area.shape != (480, 640, 3):
        raise ValueError('Task 17 reference lines require a 640x480 rectified board')
    scores = {}
    rows = np.arange(48)
    for name, (x, y, vertical) in _BOARD_LINES.items():
        patch = area[y:y+48, x:x+48]
        if not vertical:
            patch = patch.swapaxes(0, 1)
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).astype(float)
        # Across a printed line both sides must be lighter. A single block
        # edge, saturated colour or clipped line is not a focus reference.
        contrast = np.minimum(gray[:, :-12], gray[:, 12:]) - gray[:, 6:-6]
        center = contrast.argmax(axis=1) + 6
        colors = patch[rows[:, None], center[:, None] + [-6, 0, 6]]
        visible = ((contrast.max(axis=1) >= 75) & (gray[rows, center] <= 110)
                   & (np.ptp(colors, axis=2).max(axis=1) < 95))
        if visible.sum() < 24:
            continue
        visible &= abs(center - np.median(center[visible])) <= 5
        if visible.sum() < 24:
            continue
        profiles = gray[rows[:, None], center[:, None] + np.arange(-6, 7)]
        # Only measure the line, not textures elsewhere in the window.
        energy = np.square(np.diff(profiles[visible], n=2, axis=1)).sum(axis=1) / 48
        scores[name] = float(np.median(energy))
    # Lower median: with two visible references both must pass.
    values = sorted(scores.values())
    return (values[(len(values)-1)//2] if len(values) >= 2 else 0.0), scores


class VerifiedCapture:
    """Reopen for each candidate and verify pose only after finding a clear frame."""

    def __init__(self, stream, client, config, sharpness_min):
        self.stream = stream
        self.client = client
        self.config = config
        self.use_board = getattr(config.calibration, 'version', '') == BOARD_FOCUS_VERSION
        self.sharpness_min = max(BOARD_FOCUS_MIN, sharpness_min) if self.use_board else sharpness_min
        self.origin = boot_id()

    def __call__(self, batch_id, scan_id, requested_ns, evidence):
        import cv2

        deadline = requested_ns + _CAPTURE_TIMEOUT_NS
        ids = {"batch_id": batch_id, "scan_id": scan_id}
        hold = self.client.hold(operation="get", timeout_sec=_remaining(deadline), **ids)
        if (hold["boot_id"] != self.origin or hold["batch_id"] != batch_id or hold["scan_id"] != scan_id
                or not hold["confirmed_ns"] < requested_ns):
            raise ValueError("observation hold does not match this scan")
        deadline = min(deadline, hold["deadline_ns"])
        attempts = []
        evidence.update(observation_hold=hold, requested_ns=requested_ns,
                        attempts=attempts, sharpness_min=self.sharpness_min)
        if self.use_board:
            evidence['focus_method'] = 'task17-board-lines-v1'
        with self.stream.pause(deadline):
            for number in range(1, _MAX_ATTEMPTS + 1):
                attempt = {"number": number}
                attempts.append(attempt)
                image = self.stream.capture_frame(deadline)
                frame_read_ns = monotonic_ns()
                captured_at = datetime.now(timezone.utc).isoformat()
                area = rectify_image(image, self.config.raw_to_image, self.config.calibration.image_size)
                gray = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY)
                sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
                if self.use_board:
                    attempt['global_variance'] = sharpness
                    sharpness, attempt['regions'] = board_focus(area)
                _remaining(deadline)
                attempt.update(frame_read_ns=frame_read_ns, sharpness=sharpness)
                if sharpness < self.sharpness_min:
                    attempt['reason'] = ('insufficient reference lines' if self.use_board and
                                         len(attempt['regions']) < 2 else 'frame too blurred')
                    continue
                proof = self.client.hold(
                    operation="verify", hold_id=hold["hold_id"], frame_read_ns=frame_read_ns,
                    timeout_sec=_remaining(deadline), **ids,
                )
                _remaining(deadline)
                if proof["hold_id"] != hold["hold_id"] or proof["frame_read_ns"] != frame_read_ns:
                    raise ValueError("post-capture readback does not match the selected frame")
                evidence["selected_frame"] = {"pose_check": proof, "sharpness": sharpness}
                return image, captured_at
        if self.use_board:
            if all(len(a['regions']) < 2 for a in attempts):
                raise ValueError('连续四帧可见参考线不足，请检查标定板边框是否被遮挡或移出画面')
            raise ValueError(f"连续四帧参考线清晰度未通过，最高 {max(a['sharpness'] for a in attempts):.1f}，要求 {self.sharpness_min:g}")
        raise ValueError("all four new frames were too blurred")
