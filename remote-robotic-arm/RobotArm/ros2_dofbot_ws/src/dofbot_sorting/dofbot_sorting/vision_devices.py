"""Real camera / Ascend boundaries. Importing this module opens no device."""

from hashlib import sha256
from pathlib import Path
from types import TracebackType
from typing import Any, cast, Literal

import numpy as np

from .preprocess import Image, Tensor


def file_sha256(path: str | Path) -> str:
    digest = sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class OpenCVCamera:
    def __init__(self, camera_index: int, raw_size: tuple[int, int]) -> None:
        self.camera_index = camera_index
        self.raw_size = raw_size

    def __call__(self) -> Image:
        import cv2

        # Reopen after each request so an idle streaming queue cannot supply a
        # frame buffered before the caller's observing-pose confirmation.
        camera = cv2.VideoCapture(self.camera_index)
        try:
            if not camera.isOpened():
                raise RuntimeError("camera could not be opened")
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, self.raw_size[0])
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, self.raw_size[1])
            ok, frame = camera.read()
            if not ok or frame is None:
                raise RuntimeError("camera did not return a frame")
            return cast(Image, frame)
        finally:
            camera.release()


class OmModel:
    """Static FP16 OM boundary; the application retains FP32 tensors."""

    def __init__(self, path: str | Path, model_size: tuple[int, int],
                 device_id: int = 0) -> None:
        self.path = str(Path(path).resolve(strict=True))
        self.model_version = "sha256:" + file_sha256(self.path)
        self.model_size = model_size
        self.device_id = device_id
        self.session: Any = None

    def __call__(self, tensor: Tensor) -> Tensor:
        expected = (1, 3, self.model_size[1], self.model_size[0])
        if (not isinstance(tensor, np.ndarray) or tensor.dtype != np.float32
                or tensor.shape != expected or not np.isfinite(tensor).all()
                or np.any(tensor < 0) or np.any(tensor > 1)):
            raise ValueError("application input must be finite FP32 NCHW /255 in [0,1]")
        if self.session is None:
            # Device/runtime loading belongs here, never in package imports or CI.
            from ais_bench.infer.interface import InferSession
            import aclruntime

            if "sha256:" + file_sha256(self.path) != self.model_version:
                raise RuntimeError("model changed after version was recorded")
            session = InferSession(self.device_id, self.path)
            try:
                inputs = session.get_inputs()
                if len(inputs) != 1 or tuple(inputs[0].shape) != expected:
                    raise ValueError("model must have one static NCHW input matching configuration")
                outputs = session.get_outputs()
                if (len(outputs) != 1 or len(outputs[0].shape) != 3
                        or outputs[0].shape[0] != 1 or outputs[0].shape[1] <= 0
                        or outputs[0].shape[2] != 9):
                    raise ValueError("model must have one static raw output [1,N,9]")
                if any(meta.datatype != aclruntime.dtype.float16 for meta in (inputs[0], outputs[0])):
                    raise ValueError("model input and output must both be FP16")
                self.output_shape = tuple(outputs[0].shape)
            except Exception as error:
                try:
                    session.finalize()
                except Exception as cleanup_error:
                    raise error from cleanup_error
                raise
            self.session = session
        outputs = self.session.infer([np.ascontiguousarray(tensor, dtype=np.float16)])
        if len(outputs) != 1:
            raise ValueError("model must return exactly one raw prediction tensor")
        output = outputs[0]
        if (not isinstance(output, np.ndarray) or output.dtype != np.float16
                or output.shape != self.output_shape):
            raise ValueError("runtime output must match the declared FP16 shape")
        return np.ascontiguousarray(output, dtype=np.float32)

    def warmup(self) -> None:
        # Keep first-load latency outside the readiness and scan timeouts.
        width, height = self.model_size
        frame = np.zeros((1, 3, height, width), dtype=np.float32)
        for _ in range(3):
            self(frame)

    def close(self) -> None:
        if self.session is not None:
            session = self.session
            self.session = None
            session.finalize()

    def __enter__(self) -> "OmModel":
        return self

    def __exit__(self, exc_type: type[BaseException] | None, error: BaseException | None,
                 traceback: TracebackType | None) -> Literal[False]:
        try:
            self.close()
        except Exception as cleanup_error:
            if error is not None:
                raise error from cleanup_error
            raise
        return False


class FixedPredictions:
    """Explicit offline substitute. No model or device runtime is imported."""

    def __init__(self, path: str | Path) -> None:
        import numpy as np

        content = Path(path).read_bytes()
        from io import BytesIO
        self.output = np.load(BytesIO(content), allow_pickle=False)
        self.model_version = "fixture-sha256:" + sha256(content).hexdigest()

    def __call__(self, tensor: Tensor) -> Tensor:
        return self.output.copy()
