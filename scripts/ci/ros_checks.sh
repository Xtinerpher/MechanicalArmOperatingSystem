#!/usr/bin/env bash
set -eo pipefail
# ROS setup scripts may reference unset variables, so nounset is deliberately off.
source /opt/ros/humble/setup.bash
mkdir -p /artifacts
cp /ros-packages.txt /artifacts/
cd /ws
finish() {
  code=$?
  trap - EXIT
  colcon test-result --verbose > /artifacts/test-result.log 2>&1 || code=1
  cp -r log /artifacts/colcon-log 2>/dev/null || true
  exit "$code"
}
trap finish EXIT
packages=(dofbot_info dofbot_garbage_yolov5 dofbot_sorting)
colcon build --packages-select "${packages[@]}" --event-handlers console_direct+ 2>&1 | tee /artifacts/build.log
source install/setup.bash
# Humble pytest lacks _pytest.scope used by the optional AnyIO plugin.
# HTTP tests use synchronous TestClient, not the async pytest fixtures.
export PYTEST_ADDOPTS="${PYTEST_ADDOPTS:-} -p no:anyio"
colcon test --packages-select "${packages[@]}" --event-handlers console_direct+ 2>&1 | tee /artifacts/test.log
# A module-level SkipTest can end collection without failing colcon.
python3 - <<'PY'
from pathlib import Path
import xml.etree.ElementTree as ET

reports = Path('build/dofbot_sorting').rglob('*.xml')
if not any('test_task17' in case.get('classname', '') and case.find('skipped') is None
           for report in reports for case in ET.parse(report).iter('testcase')):
    raise SystemExit('Missing Task 17 sorting test execution')
PY
ros2 run dofbot_sorting sorting_smoke 2>&1 | tee /artifacts/app-smoke.log
# Register only the model resources, not the legacy native-library executable.
mkdir -p /model/share/ament_index/resource_index/packages
touch /model/share/ament_index/resource_index/packages/dofbot_moveit
mkdir -p /model/share/dofbot_moveit
cp -r /model/dofbot_moveit/{launch,urdf,meshes,rviz} /model/share/dofbot_moveit/
export AMENT_PREFIX_PATH="/model:$AMENT_PREFIX_PATH"
python3 /project/scripts/ci/model_smoke.py 2>&1 | tee /artifacts/model-smoke.log
