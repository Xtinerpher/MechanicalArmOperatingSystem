#!/usr/bin/env bash
set -eo pipefail
workspace=$(realpath "${1:?Usage: checks.sh /absolute/workspace}")
mode=${2:-full}
tools=$(cd "$(dirname "$0")/.." && pwd)
[[ "$(uname -m)" == aarch64 ]] || { echo 'Atlas validation requires ARM64.' >&2; exit 2; }
case ":${AMENT_PREFIX_PATH:-}:${CMAKE_PREFIX_PATH:-}:${COLCON_PREFIX_PATH:-}" in
  *'/install:'*|*'/install/'*)
    echo 'An existing ROS workspace overlay is active. Use a fresh Conda shell without setenv.sh.' >&2
    exit 2 ;;
esac
source /opt/ros/humble/setup.bash
[[ "${ROS_DISTRO:-}" == humble ]] || exit 2
# Atlas may be offline; use the reviewed local ROS package schema when present.
schema_catalog="$tools/../ci/ros-schema/catalog.xml"
if [[ -f "$schema_catalog" ]]; then
  XML_CATALOG_FILES="$schema_catalog${XML_CATALOG_FILES:+:$XML_CATALOG_FILES}"
  export XML_CATALOG_FILES
fi
library="$workspace/src/dofbot_moveit/lib/libdofbot_kinemarics.so"
LD_LIBRARY_PATH="$(dirname "$library"):${LD_LIBRARY_PATH:-}"
export LD_LIBRARY_PATH
mkdir -p "$workspace/evidence"
cd "$workspace"
if [[ "$mode" == smoke ]]; then
  source install/setup.bash
  python3 "$tools/ci/model_smoke.py"
  exit
fi
[[ "$mode" == full ]] || { echo 'Unknown validation mode.' >&2; exit 2; }
finish() {
  code=$?
  trap - EXIT
  colcon test-result --verbose > evidence/test-result.log 2>&1 || code=1
  exit "$code"
}
trap finish EXIT
uname -a > evidence/environment.txt
python3 --version >> evidence/environment.txt
printenv ROS_DISTRO CONDA_DEFAULT_ENV >> evidence/environment.txt || true
ldd "$library" | tee evidence/native-dependencies.txt
if grep -q 'not found' evidence/native-dependencies.txt; then
  echo 'Legacy native dependency missing; obtain an ABI-compatible library. Do not symlink KDL versions.' >&2
  exit 2
fi
# No symlink-install: candidates stay at their final version directory for life.
colcon build --packages-up-to dofbot_moveit --event-handlers console_direct+ 2>&1 | tee evidence/build.log
source install/setup.bash
colcon test --packages-up-to dofbot_moveit --event-handlers console_direct+ 2>&1 | tee evidence/test.log
python3 "$tools/ci/model_smoke.py" 2>&1 | tee evidence/model-smoke.log
ldd install/dofbot_moveit/lib/dofbot_moveit/dofbot_server | tee evidence/server-dependencies.txt
if grep -q 'not found' evidence/server-dependencies.txt; then exit 2; fi
echo 'Software checks finished; no motion or physical placement was tested.'
