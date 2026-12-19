import argparse
import json
import os
import time
from contextlib import ExitStack
from pathlib import Path

import cv2

from .garbage_grap import COLORS, GarbageGraspMove, load_bin_poses, record_bin_pose
from .garbage_identify import GarbageIdentify
from .geometry import (
    BoardCoordinates, Perspective_transform, read_XYT, read_dp, read_offsets, read_parallax,
)
from .npu_utils import AtlasDetector, draw_prediction
from .sort_session import ColorSortSession

# The camera stays open across grasps; frames queued while the arm was away are dropped.
DISCARD_FRAMES_AFTER_GRASP = 10


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="课程任务17：任意位置四色积木分拣")
    parser.add_argument("--mode", choices=("preview", "record-bin", "sort"), default="preview")
    parser.add_argument("--color", choices=COLORS, nargs="+",
                        help="record-bin 模式记录的颜色（只能一个）；"
                             "sort 模式只抓取所列颜色，按离机械臂由近到远（y 由小到大）抓取，"
                             "y 相同按置信度")
    parser.add_argument("--joints", type=float, nargs=5, metavar="DEG",
                        help="record-bin：手动输入控制界面的 1–5 号关节角，无需读回")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--workspace", type=Path, default=Path(os.environ.get(
        "ROBOT_ARM_WORKSPACE", "/home/HwHiAiUser/RobotArm"
    )))
    parser.add_argument("--model", type=Path, default=Path(
        "/home/fourth180_atlas_om_20261030/output/fourth180_bs1.om"
    ))
    parser.add_argument("--image", type=Path, help="仅 preview：推理一张原始相机图像")
    parser.add_argument("--headless", action="store_true", help="不打开 OpenCV 窗口")
    parser.add_argument("--frames", type=int, default=0, help="处理帧数；0 表示持续运行")
    parser.add_argument("--timing", action="store_true",
                        help="sort：每次抓取后打印各阶段耗时（秒）")
    parser.add_argument("--check-ik", action="store_true", help="preview 中同时检查 ROS2 逆解")
    args = parser.parse_args(argv)
    if args.frames < 0:
        parser.error("--frames 必须大于等于 0")
    if args.mode == "record-bin" and (args.color is None or len(args.color) != 1):
        parser.error("record-bin 模式需要且只能指定一个 --color")
    if args.joints is not None and args.mode != "record-bin":
        parser.error("--joints 只能用于 record-bin")
    if args.image is not None and args.mode != "preview":
        parser.error("--image 只能用于 preview")
    return args


def main(argv=None):
    args = parse_args(argv)
    config = args.workspace / "ros2_dofbot_ws/src/dofbot_garbage_yolov5/config"
    bin_config = config / "bin_poses.json"
    if args.mode == "record-bin":
        arm = None
        if args.joints is None:
            from .arm_adapter import ArmAdapter
            arm = ArmAdapter()
        pose = record_bin_pose(arm, args.color[0], bin_config, joints=args.joints)
        if args.joints is None:
            print(f"{args.color[0]} 桶位已读取并保存: {pose}", flush=True)
        else:
            print(f"{args.color[0]} 桶位角度已保存: {pose}", flush=True)
        return

    calibration = args.workspace / "Camera_Cal/config"
    observe_xy, _ = read_XYT(calibration / "XYT_config.txt")
    corners = read_dp(calibration / "dp.bin")
    board = json.loads((config / "board.json").read_text())
    coordinates = BoardCoordinates(
        **board, offset_xy=read_offsets(config / "offset.txt"),
        parallax=read_parallax(config / "parallax.json", observe_xy),
    )
    bins = load_bin_poses(bin_config) if args.mode == "sort" else {}
    missing = set(COLORS) - bins.keys()
    if args.mode == "sort" and missing:
        raise SystemExit(f"请先记录垃圾桶位置: {', '.join(sorted(missing))}")

    evidence = args.workspace / "artifacts/task17"
    evidence.mkdir(parents=True, exist_ok=True)
    headless = args.headless or not os.environ.get("DISPLAY")
    capture = None
    with ExitStack() as resources:
        kinematics = None
        node = None
        if args.mode == "sort" or args.check_ik:
            import rclpy
            from rclpy.node import Node
            from .kinematics import KinematicsClient
            rclpy.init()
            resources.callback(rclpy.shutdown)
            node = Node("dofbot_garbage_yolov5")
            resources.callback(node.destroy_node)
            kinematics = KinematicsClient(node)
            if not kinematics.client.wait_for_service(timeout_sec=20.0):
                raise RuntimeError("请先启动 ros2 run dofbot_moveit dofbot_server")
        detector = AtlasDetector(args.model, labels_path=config / "coco_names.txt")
        resources.callback(detector.close)
        sorter = None
        if args.mode == "sort":
            from .arm_adapter import ArmAdapter
            sorter = GarbageGraspMove(ArmAdapter(), kinematics, bins, observe_xy + [0, 0, 90])
            if args.timing:
                sorter.timings = {}
        identifier = GarbageIdentify(detector, coordinates, kinematics, sorter)
        session = ColorSortSession(args.color) if sorter is not None and args.color else None
        frame_count = 0
        try:
            if sorter is not None:
                sorter.observe()
            while True:
                if args.image is None:
                    if capture is None:
                        capture = cv2.VideoCapture(args.camera)
                        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                        if not capture.isOpened():
                            raise RuntimeError(f"Cannot open camera {args.camera}")
                        # The live camera misclassifies colors while exposure settles.
                        for _ in range(30):
                            ok, _ = capture.read()
                            if not ok:
                                raise RuntimeError("Camera warmup frame read failed")
                    ok, raw = capture.read()
                    if not ok or raw is None:
                        raise RuntimeError("Camera frame read failed")
                else:
                    raw = cv2.imread(str(args.image))
                    if raw is None:
                        raise ValueError(f"Cannot decode image: {args.image}")
                raw = cv2.resize(raw, (640, 480))
                image = Perspective_transform(corners, raw)
                positions = identifier.garbage_run(image)
                detections = identifier.last_detections
                frame_count += 1
                if session is not None:
                    session.see({item.color for item in detections})
                    if session.finished:
                        break
                grasp_now = sorter is not None and frame_count % 5 == 0 and (
                    positions if session is None else session.visible
                )
                record = {"frame": frame_count, "mode": args.mode, "targets_m": positions}
                if args.check_ik:
                    record["ik"] = {}
                    for color, position in positions.items():
                        try:
                            record["ik"][color] = {"joints": identifier.server_joint(position)}
                        except ValueError as exc:
                            record["ik"][color] = {"error": str(exc)}
                display = draw_prediction(image.copy(), detections, detector.labels)
                for index, (color, (x, y)) in enumerate(positions.items()):
                    cv2.putText(display, f"{color}: x={x:.3f} y={y:.3f} m",
                                (8, 22 + 22 * index), cv2.FONT_HERSHEY_SIMPLEX,
                                0.5, (0, 0, 0), 2)
                record["detections"] = [
                    {"color": item.color, "bbox_px": item.bbox_px, "confidence": item.confidence}
                    for item in detections
                ]
                # Saving three files every frame is wasted I/O while sorting; keep
                # the evidence for the frame that triggers a grasp.
                if sorter is None or grasp_now:
                    for name, output in (("raw.jpg", raw), ("preview.jpg", display)):
                        if not cv2.imwrite(str(evidence / name), output):
                            raise RuntimeError(f"Cannot save {evidence / name}")
                    (evidence / "latest.json").write_text(
                        json.dumps(record, ensure_ascii=False, indent=2) + "\n"
                    )
                print(json.dumps(record, ensure_ascii=False), flush=True)
                if not headless:
                    cv2.imshow("Task17 - q to exit", display)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
                if grasp_now:
                    grasp_started = time.monotonic()
                    grasped = identifier.grasp_one(
                        colors=None if session is None else list(session.remaining),
                        announce=None if session is None else session.announce,
                    )
                    if session is not None:
                        if grasped:
                            session.record(grasped)
                        else:
                            session.cannot_grasp()
                    if args.timing:
                        print(json.dumps({"timing_s": {
                            "grasp_total": round(time.monotonic() - grasp_started, 3),
                            **{k: round(v, 3) for k, v in sorter.timings.items()},
                        }}), flush=True)
                        sorter.timings.clear()
                    if grasped:
                        # Discard frames buffered while the arm was away from observation.
                        for _ in range(DISCARD_FRAMES_AFTER_GRASP):
                            capture.read()
                if (args.image is not None or (args.frames and frame_count >= args.frames)
                        or (session is not None and session.finished)):
                    break
        finally:
            if session is not None:
                print(session.summary(), flush=True)
            if capture is not None:
                capture.release()
            if not headless:
                cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
