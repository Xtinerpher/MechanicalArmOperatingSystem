"""Probe the calibrated board through the real ROS2 IK service; never imports Arm_Lib."""
import json
import os
from pathlib import Path

import rclpy
from rclpy.node import Node

from dofbot_garbage_yolov5.geometry import BoardCoordinates, read_offsets
from dofbot_garbage_yolov5.kinematics import KinematicsClient

workspace = Path(os.environ["ROBOT_ARM_WORKSPACE"])
config = workspace / "ros2_dofbot_ws/src/dofbot_garbage_yolov5/config"
coordinates = BoardCoordinates(
    **json.loads((config / "board.json").read_text()),
    offset_xy=read_offsets(config / "offset.txt"),
)
rclpy.init()
node = Node("task17_ik_probe")
client = KinematicsClient(node, timeout_sec=20.0)
results = []
try:
    for u in (0, 320, 640):
        for v in (0, 240, 480):
            x, y = coordinates.pixel_to_base((u, v))
            row = {"pixel": [u, v], "target_m": [x, y]}
            try:
                row["joints"] = client.solve(x, y)
            except ValueError as exc:
                row["error"] = str(exc)
            results.append(row)
            print(json.dumps(row), flush=True)
finally:
    node.destroy_node()
    rclpy.shutdown()
destination = workspace / "artifacts/task17/ik-grid.json"
destination.write_text(json.dumps(results, indent=2) + "\n")
