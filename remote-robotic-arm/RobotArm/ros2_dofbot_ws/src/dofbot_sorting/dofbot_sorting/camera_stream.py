"""Read one continuous V4L2 stream and select frames by exposure evidence."""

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
_TIMESTAMP_MASK = 0xE000
_TIMESTAMP_MONOTONIC = 0x2000
_SOURCE_MASK = 0x70000
_SOURCES = {"eof": 0, "soe": 0x10000}


@dataclass(frozen=True)
class Frame:
    stream_id: str
    timestamp_ns: int
    flags: int
    sequence: int
    payload: bytes
    received_ns: int
    received_utc_ns: int

    def exposure(self, profile):
        if (self.flags & _TIMESTAMP_MASK != _TIMESTAMP_MONOTONIC or
                self.flags & _SOURCE_MASK != _SOURCES[profile.timestamp_source] or
                not 0 < self.timestamp_ns <= self.received_ns):
            raise ValueError("camera did not provide the verified monotonic timestamp source")
        return (self.timestamp_ns - profile.exposure_before_ns,
                self.timestamp_ns + profile.exposure_after_ns)


class CameraStream:
    def __init__(self, helper, device, pixel_format, raw_size):
        self.pixel_format = pixel_format
        self.raw_size = raw_size
        self.command = [str(helper), device, *map(str, raw_size), pixel_format]
        self.condition = Condition()
        self.stopped = Event()
        self.latest = None
        self.process = None
        self.thread = Thread(target=self._run, name="sorting-v4l2", daemon=True)

    def start(self):
        self.thread.start()

    def close(self):
        self.stopped.set()
        with self.condition:
            if self.process is not None and self.process.poll() is None:
                self.process.kill()
            self.condition.notify_all()
        self.thread.join(timeout=3)

    def _run(self):
        while not self.stopped.is_set():
            stream_id = uuid4().hex
            process = None
            try:
                with self.condition:
                    if self.stopped.is_set():
                        return
                    process = subprocess.Popen(self.command, stdout=subprocess.PIPE)
                    self.process = process
                with process.stdout as output:
                    while not self.stopped.is_set():
                        packed = output.read(_HEADER.size)
                        if len(packed) != _HEADER.size:
                            break
                        timestamp, flags, sequence, size = _HEADER.unpack(packed)
                        if not 0 < size <= self.raw_size[0] * self.raw_size[1] * 4:
                            break
                        payload = output.read(size)
                        if len(payload) != size:
                            break
                        frame = Frame(stream_id, timestamp, flags, sequence, payload, monotonic_ns(), time_ns())
                        with self.condition:
                            self.latest = frame
                            self.condition.notify_all()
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

    def fresh(self):
        with self.condition:
            frame = self.latest
            if frame is None or monotonic_ns() - frame.received_ns > 2_000_000_000:
                raise ValueError("camera frame unavailable")
            return frame

    def next_frame(self, previous, deadline_ns):
        with self.condition:
            while not self.stopped.is_set():
                remaining = (deadline_ns - monotonic_ns()) / 1e9
                if remaining <= 0:
                    break
                current = self.latest
                if current is not None and current is not previous:
                    return current
                self.condition.wait(remaining)
        raise TimeoutError("timed out waiting for a fresh camera frame")

    def image(self, frame):
        import cv2
        import numpy as np
        width, height = self.raw_size
        data = np.frombuffer(frame.payload, dtype=np.uint8)
        if self.pixel_format == "mjpg":
            image = cv2.imdecode(data, cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
        else:
            image = cv2.cvtColor(data.reshape(height, width, 2), cv2.COLOR_YUV2BGR_YUY2)
        validate_image(image, self.raw_size)
        return image

    def latest_image(self):
        return self.image(self.fresh())


class VerifiedCapture:
    def __init__(self, stream, client, config, profile):
        self.stream = stream
        self.client = client
        self.config = config
        self.profile = profile
        self.origin = boot_id()

    def __call__(self, batch_id, scan_id, requested_ns, evidence):
        import cv2

        deadline = requested_ns + int(self.profile.capture_timeout_s * 1e9)
        ids = {"batch_id": batch_id, "scan_id": scan_id}

        def call(operation, **data):
            remaining = (deadline - monotonic_ns()) / 1e9
            if remaining <= 0:
                raise TimeoutError("formal capture budget exhausted")
            return self.client.hold(operation=operation, timeout_sec=remaining, **ids, **data)

        hold = call("get")
        if (hold["boot_id"] != self.origin or hold["profile_sha256"] != self.profile.digest or
                hold["batch_id"] != batch_id or hold["scan_id"] != scan_id):
            raise ValueError("observation hold identity or capture profile mismatch")
        deadline = min(deadline, hold["deadline_ns"])
        boundary = max(hold["confirmed_ns"], requested_ns)
        previous = None
        source = None
        attempts = []
        evidence.update(observation_hold=hold, requested_ns=requested_ns, rejected_frames=attempts)
        for _ in range(3):
            while True:
                frame = self.stream.next_frame(previous, deadline)
                previous = frame
                if source is not None and frame.stream_id != source:
                    raise ValueError("camera restarted during formal capture")
                source = frame.stream_id
                earliest, latest = frame.exposure(self.profile)
                if earliest > boundary:
                    boundary = earliest
                    break
                evidence["last_old_frame"] = {
                    "stream_id": source, "frame_sequence": frame.sequence,
                    "exposure_start_ns": earliest, "exposure_end_ns": latest,
                }
            if latest >= deadline:
                raise TimeoutError("entire exposure cannot fit within the capture deadline")
            if latest >= monotonic_ns():
                self.stream.stopped.wait((latest - monotonic_ns() + 1) / 1e9)
            proof = call("verify", hold_id=hold["hold_id"], stream_id=source,
                         frame_sequence=frame.sequence, exposure_start_ns=earliest, exposure_end_ns=latest)
            if (proof["hold_id"] != hold["hold_id"] or proof["stream_id"] != source or
                    proof["frame_sequence"] != frame.sequence or proof["exposure_start_ns"] != earliest or
                    proof["exposure_end_ns"] != latest):
                raise ValueError("frame and observation evidence differ")
            image = self.stream.image(frame)
            area = rectify_image(image, self.config.raw_to_image, self.config.calibration.image_size)
            gray = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY)
            sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            if monotonic_ns() >= deadline:
                raise TimeoutError("formal capture budget exhausted")
            proof.update(requested_ns=requested_ns, sharpness=sharpness,
                         sharpness_min=self.profile.sharpness_min,
                         timestamp_source=self.profile.timestamp_source, timestamp_ns=frame.timestamp_ns)
            if sharpness >= self.profile.sharpness_min:
                evidence["selected_frame"] = proof
                captured_ns = frame.received_utc_ns + earliest - frame.received_ns
                return image, datetime.fromtimestamp(captured_ns / 1e9, timezone.utc).isoformat()
            attempts.append({"frame_sequence": frame.sequence, "stream_id": source,
                             "exposure_start_ns": earliest, "exposure_end_ns": latest,
                             "sharpness": sharpness, "reason": "frame too blurred"})
        raise ValueError("three verified frames were too blurred")
