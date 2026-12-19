# Source this file from bash before running the task 17 commands.
export ROBOT_ARM_WORKSPACE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if ! declare -F conda >/dev/null; then
  source /root/miniconda3/etc/profile.d/conda.sh || return 1
fi
conda activate ros-arm-env || return 1
source /opt/ros/humble/setup.bash || return 1
if [[ -f /usr/local/Ascend/ascend-toolkit/set_env.sh ]]; then
  source /usr/local/Ascend/ascend-toolkit/set_env.sh || return 1
fi
if [[ -f "$ROBOT_ARM_WORKSPACE/ros2_dofbot_ws/install/local_setup.bash" ]]; then
  source "$ROBOT_ARM_WORKSPACE/ros2_dofbot_ws/install/local_setup.bash" || return 1
fi
export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}:/usr/lib:/usr/lib/aarch64-linux-gnu:/usr/local/lib"
export ROS_LOG_DIR="$ROBOT_ARM_WORKSPACE/artifacts/task17/ros-logs"
export ROS_DOMAIN_ID=83 ROS_LOCALHOST_ONLY=1
export PYTHONPATH="$ROBOT_ARM_WORKSPACE/artifacts/web-deps:${PYTHONPATH:-}"
