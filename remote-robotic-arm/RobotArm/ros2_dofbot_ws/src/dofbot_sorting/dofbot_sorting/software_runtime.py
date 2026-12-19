"""Real HTTP/SQLite/browser runtime with explicit synthetic device boundaries."""

import argparse
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from threading import Event, Lock, Thread
import time

from .backend_cli import writer_lock
from .backend_contracts import DEVICES, unavailable_readiness, utc_now
from .control import CoordinatorControl
from .coordinator import BatchCoordinator
from .contracts import MotionStatus
from .storage import Queries, Store, initialize_database


class SoftwareDevices:
    """Invented pixels/IK and echo readback. Never imports ROS or Arm_Lib."""

    def __init__(self, image_root, *, vision_config, delay=0.3, scenario="normal"):
        import numpy as np
        from .arm_device import DryRunActuator
        from .images import FileImageStore
        from .motion import MotionConfig, MotionExecutor
        from .vision import VisionScanner
        from .vision_config import VisionConfig

        self.np, self.delay, self.scenario = np, delay, scenario
        self.colors = ["red", "green", "blue", "yellow"]
        self.batch_id = None
        self.sort_count = 0
        self.lock = Lock()
        self.config = VisionConfig.load(vision_config)
        if self.config.data["kind"] != "synthetic":
            raise ValueError("software devices require the synthetic vision profile")
        self.model_version = "synthetic-device-predictions-v1"
        self.scanner = VisionScanner(
            self.capture,
            self.infer,
            FileImageStore(image_root),
            config=self.config,
            model_version=self.model_version,
        )
        self.motion_config = MotionConfig(
            (90,) * 5,
            {b: (90,) * 5 for b in ("harmful", "kitchen", "recyclable", "other")},
            ((0, 180),) * 5,
            1,
            20,
            133,
            (0, 0, 0),
            (-160, 160, 0, 240),
            30,
            1,
        )
        self.actuator = DryRunActuator((90,) * 5, self.motion_config.gripper_open_deg)
        self.executor = MotionExecutor(self, self.actuator, self.motion_config)

    def capture(self):
        import cv2

        if self.scenario == "capture-error":
            raise OSError("synthetic capture failure")
        image = self.np.full((480, 640, 3), 235, self.np.uint8)
        colors = {
            "red": (0, 0, 220),
            "green": (0, 160, 0),
            "blue": (220, 50, 0),
            "yellow": (0, 210, 230),
        }
        for i, color in enumerate(self.colors):
            x = 100 + i * 100
            y = self._height(color)
            cv2.rectangle(image, (x - 20, y - 20), (x + 20, y + 20), colors[color], -1)
        return image

    @staticmethod
    def _height(color):
        return {"red": 300, "green": 180, "blue": 100, "yellow": 240}[color]

    def infer(self, tensor):
        rows = []
        for i, color in enumerate(self.colors if self.scenario != "missing" else []):
            row = [100 + i * 100, self._height(color) + 80, 40, 40, 0.99, 0, 0, 0, 0]
            row[5 + ["red", "green", "blue", "yellow"].index(color)] = 0.99
            rows.append(row)
            if self.scenario == "ambiguous":
                duplicate = list(row)
                duplicate[1] = 480
                rows.append(duplicate)
        return self.np.array([rows], dtype=self.np.float32).reshape(1, -1, 9)

    def solve(self, *args, **kwargs):
        from .motion import KinematicsSolution

        return KinematicsSolution(True, (90,) * 5)

    def scan(self, batch_id, scan_id):
        with self.lock:
            if batch_id != self.batch_id:
                self.colors = ["red", "green", "blue", "yellow"]
                self.batch_id = batch_id
                self.sort_count = 0
            time.sleep(self.delay)
            return asdict(self.scanner.scan(batch_id, scan_id))

    def motion(self, command, *, submitted, feedback, result):
        submitted()
        time.sleep(self.delay)
        if self.scenario == "unknown" and command.action == "sort":
            return MotionStatus(
                command.command_id, "unknown", reason="synthetic lost motion result"
            )
        def report(status):
            if status.state in ("accepted", "running"):
                feedback(status)
                if status.state == "running":
                    time.sleep(self.delay)

        status = self.executor.execute(command, feedback=report)
        if status.state == "completed" and command.action == "sort":
            color = {
                "harmful": "red",
                "kitchen": "green",
                "recyclable": "blue",
                "other": "yellow",
            }[command.bin_id]
            with self.lock:
                self.sort_count += 1
                retain = self.scenario == "stuck" or (self.scenario == "retry" and self.sort_count == 1)
                if not retain and color in self.colors:
                    self.colors.remove(color)
        return status


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run-dir",
        type=Path,
        required=True,
        help="new directory; never reuses an existing DB",
    )
    parser.add_argument("--static-root", type=Path, required=True)
    parser.add_argument("--vision-config", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--delay", type=float, default=0.3)
    parser.add_argument(
        "--scenario",
        choices=("normal", "retry", "stuck", "missing", "ambiguous", "capture-error", "unknown"),
        default="normal",
    )
    args = parser.parse_args(argv)
    if args.delay < 0:
        parser.error("delay cannot be negative")
    args.run_dir.mkdir(parents=True, exist_ok=False)
    database = args.run_dir / "records.sqlite"
    images = args.run_dir / "images"
    initialize_database(database)
    from .http_api import create_app
    from .localization import Localizer
    import uvicorn

    with writer_lock(database):
        devices = SoftwareDevices(
            images,
            vision_config=args.vision_config,
            delay=args.delay,
            scenario=args.scenario,
        )

        def probe():
            if scheduler.fault:
                return unavailable_readiness(
                    "software coordinator halted; inspect logs and restart"
                )
            now = utc_now()
            return {
                "ready": True,
                "checked_at": now,
                "placement_instructions": [
                    "软件验证：图像、逆解和回读均为受控替身，不连接机械臂。"
                ],
                "devices": [
                    {
                        "id": d,
                        "ready": True,
                        "checked_at": now,
                        "reason": "受控软件替身，无设备连接",
                    }
                    for d in DEVICES
                ],
            }

        control = CoordinatorControl(Store(database), probe=probe)
        scheduler = BatchCoordinator(
            control,
            devices,
            Localizer(devices.config.calibration),
            images,
            config_sha256=devices.config.sha256,
            model_version=devices.model_version,
            adoption_threshold=0.5,
        )
        stopped = Event()

        def work():
            while not stopped.is_set():
                scheduler.step()
                stopped.wait(0.05)

        worker = Thread(target=work, name="software-batch-coordinator")
        app = create_app(
            Queries(database),
            control,
            image_root=images,
            static_root=args.static_root,
            allowed_origins=[
                f"http://127.0.0.1:{args.port}",
                f"http://localhost:{args.port}",
            ],
        )
        previous = app.router.lifespan_context

        @asynccontextmanager
        async def lifespan(app):
            worker.start()
            try:
                async with previous(app):
                    yield
            finally:
                stopped.set()
                try:
                    scheduler.request_shutdown()
                finally:
                    worker.join(timeout=max(10, args.delay * 2 + 5))
                if worker.is_alive():
                    raise RuntimeError("software worker failed to stop")
                if scheduler.fault:
                    print("coordinator halted: " + scheduler.fault, flush=True)

        app.router.lifespan_context = lifespan
        print(
            "SOFTWARE ONLY: synthetic devices; no ROS, OM, camera or actuator access.",
            flush=True,
        )
        uvicorn.run(app, host="127.0.0.1", port=args.port, workers=1, access_log=False)


if __name__ == "__main__":
    main()
