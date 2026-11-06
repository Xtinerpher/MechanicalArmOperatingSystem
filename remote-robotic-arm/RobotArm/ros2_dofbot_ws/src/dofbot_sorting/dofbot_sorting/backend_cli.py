"""Explicit initialization, read-only HTTP serving, or coordinator endpoint runtime."""

import argparse
from contextlib import contextmanager
from pathlib import Path
import os


@contextmanager
def writer_lock(database):
    """One coordinating writer process per DB, including during recovery."""
    path = Path(str(Path(database).resolve()) + ".writer.lock")
    with path.open("a+b") as handle:
        if path.stat().st_size == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init-db", help="offline create-only initialization; never migrates existing files")
    init.add_argument("--database", type=Path, required=True)
    serve = sub.add_parser("serve", help="FastAPI read-only DB queries + ROS control gateway (one worker)")
    serve.add_argument("--database", type=Path, required=True)
    serve.add_argument("--image-root", type=Path, required=True)
    serve.add_argument("--static-root", type=Path)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--allowed-origin", action="append", required=True)
    serve.add_argument("--ros-timeout", type=float, default=3.0)
    coordinate = sub.add_parser("coordinator", help="no-motion control/storage endpoint runtime; no verified probes by default")
    coordinate.add_argument("--database", type=Path, required=True)
    coordinate.add_argument("--lease-seconds", type=float, default=10.0)
    coordinate.add_argument("--heartbeat-interval-ms", type=int, default=2000)
    args = parser.parse_args(argv)
    from .storage import Queries, Store, initialize_database
    if args.command == "init-db":
        initialize_database(args.database)
        print("Initialized schema v1:", args.database.resolve())
    elif args.command == "serve":
        secret = os.environ.get("SORTING_PAGE_SECRET", "").encode("utf-8")
        if len(secret) < 32:
            parser.error("serve requires SORTING_PAGE_SECRET with at least 32 bytes; retain it across Web restarts")
        import uvicorn
        from .http_api import create_app
        from .ros_web import RosGateway
        app = create_app(Queries(args.database), RosGateway(timeout_seconds=args.ros_timeout), image_root=args.image_root,
                         static_root=args.static_root, allowed_origins=args.allowed_origin, page_secret=secret)
        # One ROS lifecycle and bounded gateway per HTTP process.
        uvicorn.run(app, host=args.host, port=args.port, workers=1, access_log=False)
    else:
        import rclpy
        from rclpy.context import Context
        from rclpy.executors import SingleThreadedExecutor
        from .control import CoordinatorControl
        from .ros_backend import create_control_node
        with writer_lock(args.database):
            control = CoordinatorControl(Store(args.database), lease_seconds=args.lease_seconds,
                                         heartbeat_interval_ms=args.heartbeat_interval_ms)
            context = Context()
            rclpy.init(context=context)
            node = create_control_node(control, context=context)
            executor = SingleThreadedExecutor(context=context)
            executor.add_node(node)
            try:
                executor.spin()
            except KeyboardInterrupt:
                pass
            finally:
                executor.shutdown(timeout_sec=5.0)
                executor.remove_node(node)
                node.destroy_node()
                if context.ok():
                    context.shutdown()


if __name__ == "__main__":
    main()
