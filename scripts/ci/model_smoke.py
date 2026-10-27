"""Exercise only the model-display launch; never start a kinematics/actuator node."""
import os
from pathlib import Path
import signal
import subprocess
import time

# Reserve domain 83 for local model checks so live Atlas topics cannot satisfy
# this probe or receive its synthetic joint states. No hardware nodes run here.
os.environ['ROS_DOMAIN_ID'] = '83'
os.environ['ROS_LOCALHOST_ONLY'] = '1'

import rclpy
from rclpy.qos import QoSProfile, DurabilityPolicy
from sensor_msgs.msg import JointState
from std_msgs.msg import String
from ament_index_python.packages import get_package_share_directory

model = Path(get_package_share_directory('dofbot_moveit')) / 'urdf/dofbot.urdf'
subprocess.run(['xacro', str(model)], check=True, stdout=subprocess.DEVNULL)
rclpy.init()
node = rclpy.create_node('ci_model_observer')
observed = set()
subscriptions = [
    node.create_subscription(JointState, '/joint_states', lambda _: observed.add('joints'), 10),
    node.create_subscription(String, '/robot_description', lambda _: observed.add('description'),
                             QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)),
]
proc = None
try:
    proc = subprocess.Popen(['ros2', 'launch', 'dofbot_moveit', 'dofbot_moveit.launch.py',
                             'gui:=false', 'rviz:=false'], start_new_session=True)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and len(observed) < 2:
        if proc.poll() is not None:
            raise SystemExit('Model launch exited before publishing model and joints.')
        rclpy.spin_once(node, timeout_sec=0.2)
    if len(observed) != 2:
        raise SystemExit(f'Missing model publications; observed: {observed}')
    print('PASS: URDF expands; headless launch publishes model and joint state. No physics or hardware acceptance.')
finally:
    if proc is not None and proc.poll() is None:
        os.killpg(proc.pid, signal.SIGINT)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
    node.destroy_node()
    rclpy.shutdown()
