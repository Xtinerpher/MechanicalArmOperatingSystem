"""One coordinating writer with real ROS Scan/Motion and non-motion probes."""

import argparse
from contextlib import ExitStack
import json
import math
from pathlib import Path
from threading import Event, Thread
from time import monotonic_ns

from .backend_contracts import DEVICES, unavailable_readiness, utc_now
from .coordinator import BatchCoordinator
from .contracts import MotionStatus
from .localization import Localizer
from .runtime_config import load_motion, match_profiles
from .scan_safety import ScanProfile, boot_id
from .vision_config import VisionConfig


class RosTransport:
    def __init__(self, *, context, scan_timeout, motion_timeout, capture_profile=None):
        from .ros_client import SortingClient

        self.client = SortingClient(context=context)
        self.scan_timeout, self.motion_timeout = scan_timeout, motion_timeout
        self.capture_profile = capture_profile
        self.origin = boot_id() if capture_profile else ""

    def scan(self, batch_id, scan_id, *, observe_command_id=""):
        from dofbot_info.srv import Scan

        request = Scan.Request(batch_id=batch_id, scan_id=scan_id)
        hold = None
        if self.capture_profile is None:
            response = self.client.scan(request, timeout_sec=self.scan_timeout)
        else:
            deadline = monotonic_ns() + int(self.scan_timeout * 1e9)
            ids = {"batch_id": batch_id, "scan_id": scan_id}

            def remaining():
                timeout = (deadline - monotonic_ns()) / 1e9
                if timeout <= 0:
                    raise TimeoutError("scan and observation hold budget exhausted")
                return timeout

            hold = self.client.hold(operation="begin", observe_command_id=observe_command_id,
                                    deadline_ns=deadline, timeout_sec=remaining(), **ids)
            if (hold["boot_id"] != self.origin or hold["profile_sha256"] != self.capture_profile.digest or
                    hold["batch_id"] != batch_id or hold["scan_id"] != scan_id or
                    hold["observe_command_id"] != observe_command_id):
                raise ValueError("uncorrelated observation hold or mismatched profile")
            response = self.client.scan(request, timeout_sec=remaining())
            ended = self.client.hold(operation="finish", hold_id=hold["hold_id"], timeout_sec=remaining(), **ids)
            if ended["invalidated"] and response.status == "OK":
                raise ValueError("observation hold was invalidated before scan commit")
        return {
            **({"_observation_hold": hold} if hold else {}),
            **{
                key: getattr(response, key)
                for key in (
                    "scan_id",
                    "status",
                    "image_space",
                    "model_version",
                    "original_image_ref",
                    "annotated_image_ref",
                    "reason",
                )
            },
            "detections": [
                {
                    "detection_id": d.detection_id,
                    "color": d.color,
                    "bbox_px": list(d.bbox_px),
                    "score": d.score,
                }
                for d in response.detections
            ],
        }

    def motion(self, command, *, submitted, feedback, result):
        from dofbot_info.action import Motion
        from dofbot_info.msg import PointMm

        goal = Motion.Goal(
            command_id=command.command_id,
            action=command.action,
            bin_id=command.bin_id,
            pick_mm=[PointMm(**vars(command.pick_mm))] if command.pick_mm else [],
        )

        def on_feedback(message):
            f = message.feedback
            # Executor sends terminal feedback as well as the result channel.
            # Persist the authoritative terminal only from the result channel.
            if f.state in ("accepted", "running"):
                feedback(
                    MotionStatus(
                        f.command_id,
                        f.state,
                        phase=f.phase,
                        error_code=f.error_code,
                        reason=f.reason,
                    )
                )

        terminal = self.client.motion(
            goal,
            timeout_sec=self.motion_timeout,
            feedback_callback=on_feedback,
            submitted_callback=submitted,
        )
        return MotionStatus(
            terminal.command_id,
            terminal.state,
            phase=terminal.phase,
            error_code=terminal.error_code,
            reason=terminal.reason,
        )

    def close(self):
        self.client.close()


class RosProbes:
    def __init__(
        self,
        *,
        context,
        store,
        vision,
        motion_sha256,
        model_version,
        mode,
        timeout,
        image_root,
        capture_sha256="",
    ):
        from .ros_client import SortingClient
        from std_srvs.srv import Trigger

        self.client = SortingClient(context=context)
        self.Trigger = Trigger
        self.vision_client = self.client.node.create_client(
            Trigger, "/sorting/vision_ready"
        )
        self.motion_client = self.client.node.create_client(
            Trigger, "/sorting/motion_ready"
        )
        self.store, self.vision = store, vision
        self.motion_sha256, self.mode, self.timeout = motion_sha256, mode, timeout
        self.model_version = model_version
        self.capture_sha256 = capture_sha256
        self.image_root = Path(image_root)
        self.scheduler = None
        self.transport = None

    def __call__(self):
        if self.scheduler and self.scheduler.fault:
            return unavailable_readiness("coordinator halted; inspect and restart")
        if self.transport and self.transport.client._motion_review_required:
            return unavailable_readiness(
                "motion client requires inspection and restart after unknown result"
            )
        try:
            vision = self.client._call(
                self.vision_client, self.Trigger.Request(), self.timeout
            )
            motion = self.client._call(
                self.motion_client, self.Trigger.Request(), self.timeout
            )
            if not vision.success or not motion.success:
                return unavailable_readiness("device preflight is not ready")
            v, m = json.loads(vision.message), json.loads(motion.message)
            if (
                v["config_sha256"] != self.vision.sha256
                or v["model_version"] != self.model_version
                or m["motion_sha256"] != self.motion_sha256
                or m["mode"] != self.mode
                or (self.capture_sha256 and (
                    v.get("capture_sha256") != self.capture_sha256 or
                    m.get("capture_sha256") != self.capture_sha256))
            ):
                return unavailable_readiness(
                    "running nodes do not match the selected profiles/mode"
                )
            with self.store.connection() as conn:
                conn.execute("SELECT count(*) FROM batches").fetchone()
            self.image_root.mkdir(parents=True, exist_ok=True)
            now = utc_now()
            return {
                "ready": True,
                "checked_at": now,
                "devices": [
                    {
                        "id": d,
                        "ready": True,
                        "checked_at": (
                            v["checked_at"] if d in ("camera", "inference") else now
                        ),
                        "reason": "live non-motion preflight",
                    }
                    for d in DEVICES
                ],
                "placement_instructions": self.vision.data["placement_instructions"],
            }
        except Exception:
            return unavailable_readiness(
                "live device/configuration evidence unavailable"
            )

    def close(self):
        self.client.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--image-root", type=Path, required=True)
    parser.add_argument("--vision-config", type=Path, required=True)
    parser.add_argument("--motion-config", type=Path, required=True)
    parser.add_argument("--capture-profile", type=Path, help="required for real mode")
    parser.add_argument("--mode", choices=("dry-run", "real"), default="dry-run")
    parser.add_argument("--scan-timeout", type=float, required=True)
    parser.add_argument("--motion-timeout", type=float, required=True)
    parser.add_argument("--probe-timeout", type=float, required=True)
    parser.add_argument("--adoption-threshold", type=float, required=True)
    args = parser.parse_args(argv)
    if any(
        not math.isfinite(v) or v <= 0
        for v in (args.scan_timeout, args.motion_timeout, args.probe_timeout)
    ):
        parser.error("positive measured timeout budgets required")
    vision = VisionConfig.load(args.vision_config)
    if vision.data["kind"] != "measured" or vision.data.get("verified") is not True:
        parser.error(
            "live coordinator requires verified current camera/plane configuration"
        )
    if not vision.candidate_threshold <= args.adoption_threshold <= 1:
        parser.error("adoption threshold must be between candidate threshold and 1")
    motion, motion_sha256, profile = load_motion(
        args.motion_config, real=args.mode == "real"
    )
    match_profiles(vision, motion, profile)
    if (args.mode == "real") != bool(args.capture_profile):
        parser.error("select a measured --capture-profile for real mode only")
    capture_profile = None
    if args.capture_profile:
        try:
            capture_profile = ScanProfile.load(args.capture_profile)
            if (capture_profile.vision_sha256 != vision.sha256 or
                    capture_profile.motion_sha256 != motion_sha256 or
                    capture_profile.capture_timeout_s >= args.scan_timeout):
                raise ValueError("capture profile or scan time budgets do not match")
        except (OSError, KeyError, TypeError, ValueError) as error:
            parser.error(str(error))
    if (
        not isinstance(profile.get("model_version"), str)
        or not profile["model_version"].startswith("sha256:")
        or len(profile["model_version"]) != 71
    ):
        parser.error("motion profile must pin model_version as sha256:<64 hex digits>")
    try:
        int(profile["model_version"][7:], 16)
    except ValueError:
        parser.error("invalid model digest")
    if not vision.data.get("placement_instructions"):
        parser.error("measured placement instructions required")
    from .backend_cli import writer_lock
    from .control import CoordinatorControl
    from .storage import Store
    from .ros_backend import create_control_node
    import rclpy
    from rclpy.context import Context
    from rclpy.executors import SingleThreadedExecutor

    with writer_lock(args.database), ExitStack() as resources:
        context = Context()
        rclpy.init(context=context)
        resources.callback(lambda: context.shutdown() if context.ok() else None)
        transport = RosTransport(
            context=context,
            scan_timeout=args.scan_timeout,
            motion_timeout=args.motion_timeout,
            capture_profile=capture_profile,
        )
        resources.callback(transport.close)
        probes = RosProbes(
            context=context,
            store=Store(args.database),
            vision=vision,
            motion_sha256=motion_sha256,
            model_version=profile["model_version"],
            mode=args.mode,
            timeout=args.probe_timeout,
            image_root=args.image_root,
            capture_sha256=capture_profile.digest if capture_profile else "",
        )
        resources.callback(probes.close)
        probes.transport = transport
        control = CoordinatorControl(probes.store, probe=probes)
        scheduler = BatchCoordinator(
            control,
            transport,
            Localizer(vision.calibration),
            args.image_root,
            config_sha256=vision.sha256,
            model_version=profile["model_version"],
            adoption_threshold=args.adoption_threshold,
            require_capture_proof=capture_profile is not None,
        )
        probes.scheduler = scheduler
        node = create_control_node(control, context=context)
        resources.callback(node.destroy_node)
        executor = SingleThreadedExecutor(context=context)
        executor.add_node(node)
        resources.callback(lambda: executor.shutdown(timeout_sec=5))
        stopped = Event()

        def work():
            while not stopped.is_set():
                scheduler.step()
                stopped.wait(0.1)

        worker = Thread(target=work, name="sorting-batch-worker")
        worker.start()
        try:
            executor.spin()
        except KeyboardInterrupt:
            pass
        finally:
            stopped.set()
            try:
                scheduler.request_shutdown()
            finally:
                worker.join(timeout=max(args.scan_timeout, args.motion_timeout) + 5)
            if worker.is_alive():
                raise RuntimeError(
                    "transport did not respect shutdown deadline; unresolved state retained"
                )
            if scheduler.fault:
                raise RuntimeError("coordinator halted: " + scheduler.fault)


if __name__ == "__main__":
    main()
