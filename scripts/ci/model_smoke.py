"""Exercise only the model-display launch; never start a kinematics/actuator node."""
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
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
launch_log = tempfile.TemporaryFile()
shutdown_error = ''
try:
    proc = subprocess.Popen(['ros2', 'launch', 'dofbot_moveit', 'dofbot_moveit.launch.py',
                             'gui:=false', 'rviz:=false'], start_new_session=True,
                            stdout=launch_log, stderr=subprocess.STDOUT)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and len(observed) < 2:
        if proc.poll() is not None:
            raise SystemExit('Model launch exited before publishing model and joints.')
        rclpy.spin_once(node, timeout_sec=0.2)
    if len(observed) != 2:
        raise SystemExit(f'Missing model publications; observed: {observed}')
finally:
    try:
        if proc is not None:
            shutdown_offset = os.fstat(launch_log.fileno()).st_size
            if proc.poll() is None:
                # launch forwards SIGINT to its children; signalling the group doubles it.
                proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    shutdown_error = 'Model launch required SIGKILL after shutdown timed out.'
            else:
                shutdown_error = 'Model launch exited before shutdown was requested.'
            # A launcher can exit zero after a child crashes, or leave children alive.
            try:
                os.killpg(proc.pid, 0)
            except ProcessLookupError:
                pass
            else:
                os.killpg(proc.pid, signal.SIGKILL)
                shutdown_error = shutdown_error or 'Model launch left processes behind.'
            proc.wait(timeout=5)
            launch_log.seek(0)
            output = launch_log.read()
            print(output.decode(errors='replace'), end='')
            if proc.returncode not in (0, -signal.SIGINT):
                shutdown_error = shutdown_error or f'Model launcher exit code: {proc.returncode}.'
            for match in re.finditer(rb'process has died \[pid \d+, exit code (-?\d+),', output):
                code = int(match.group(1))
                if code != -signal.SIGINT or match.start() < shutdown_offset:
                    shutdown_error = shutdown_error or f'Model child exit code: {code}.'
    finally:
        launch_log.close()
        node.destroy_node()
        rclpy.shutdown()
    if shutdown_error:
        raise SystemExit(shutdown_error)

print('PASS: URDF expands; headless launch publishes model and joint state; processes stopped. No physics or hardware acceptance.')
