#!/usr/bin/env bash
set -eo pipefail
TASK17_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
source "$TASK17_ROOT/ros2_dofbot_ws/setenv.sh"
cd "$TASK17_ROOT/ros2_dofbot_ws"
# colcon is installed for system Python; the node's entry point must use ros-arm-env.
export PYTHONPATH="$CONDA_PREFIX/lib/python3.10/site-packages:${PYTHONPATH:+$PYTHONPATH:}/usr/lib/python3/dist-packages"
export OPENBLAS_NUM_THREADS=1
export OMP_NUM_THREADS=1
export MAKEFLAGS=-j2 CMAKE_BUILD_PARALLEL_LEVEL=2
"$CONDA_PREFIX/bin/python" /usr/bin/colcon build --symlink-install \
  --executor sequential --packages-select dofbot_info dofbot_moveit dofbot_garbage_yolov5 dofbot_sorting \
  --cmake-args -DPython3_EXECUTABLE=/usr/bin/python3 \
  -DBUILD_TESTING=OFF
