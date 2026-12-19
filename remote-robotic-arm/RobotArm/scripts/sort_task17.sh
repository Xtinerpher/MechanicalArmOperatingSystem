#!/usr/bin/env bash
# Run on Atlas: bash scripts/sort_task17.sh <red|green|blue|yellow> [label]
# One complete pick-and-place of the requested colour, for field acceptance.
# Moves the arm. Keep hands clear; Ctrl+C stops after the current motion step.
set -eo pipefail

color="${1:?usage: bash scripts/sort_task17.sh <red|green|blue|yellow> [label]}"
label="${2:-run}"
case "$color" in red|green|blue|yellow) ;; *) echo "Unknown colour: $color" >&2; exit 2 ;; esac

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
source ros2_dofbot_ws/setenv.sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
mkdir -p "$ROS_LOG_DIR"
run_dir="artifacts/task17/sort-$(date +%Y%m%d-%H%M%S)-$color-$label"
mkdir -p "$run_dir"

# The observation pose must match the calibration exactly; 1 deg on servo 1 moves targets 4-5 mm.
read -r obs_x obs_y < <(awk -F= '$1=="x"{x=$2} $1=="y"{y=$2} END{print x, y}' Camera_Cal/config/XYT_config.txt)
readback="$(python - <<PY
import time
from Arm_Lib import Arm_Device
arm = Arm_Device()
values = []
for servo in range(1, 7):
    values.append(arm.Arm_serial_servo_read(servo))
    time.sleep(0.05)
print(" ".join(str(value) for value in values))
PY
)"
read -r s1 s2 _ <<<"$readback"
echo "Servo readback: $readback (calibrated observation $obs_x $obs_y)"
if [[ "$s1" != "$obs_x" || "$s2" != "$obs_y" ]]; then
  echo "Servos 1/2 must read exactly $obs_x/$obs_y before sorting. Move the arm to the" >&2
  echo "observation pose (approach servo 1 from 2 deg away), then run again." >&2
  exit 1
fi

if ! timeout 10 ros2 service list --no-daemon 2>/dev/null | grep -qx /trial_service; then
  echo "Starting IK service (log: $run_dir/ik-server.log)"
  nohup ros2 run dofbot_moveit dofbot_server > "$run_dir/ik-server.log" 2>&1 < /dev/null &
  for _ in $(seq 30); do
    timeout 5 ros2 service list --no-daemon 2>/dev/null | grep -qx /trial_service && break
    sleep 1
  done
fi

echo "Preview: 10 frames with IK check (no motion)"
python -m dofbot_garbage_yolov5.main --mode preview --headless --check-ik --frames 10 \
  > "$run_dir/preview.log" 2>&1
cp artifacts/task17/{raw.jpg,preview.jpg,latest.json} "$run_dir/"
python - "$run_dir/latest.json" "$color" <<'PY'
import json, sys
record, color = json.load(open(sys.argv[1])), sys.argv[2]
seen = sorted({item["color"] for item in record["detections"]})
print(f"Detected: {', '.join(seen) or 'nothing'}")
if color not in record["targets_m"]:
    sys.exit(f"No {color} block detected; nothing was moved")
x, y = record["targets_m"][color]
ik = record["ik"][color]
print(f"{color} target: x={x:.4f} y={y:.4f} m; IK: {ik.get('joints') or ik.get('error')}")
if "joints" not in ik:
    sys.exit(f"{color} block is not reachable; nothing was moved")
PY

echo "Sorting $color now"
python -m dofbot_garbage_yolov5.main --mode sort --headless --frames 5 --color "$color" \
  > "$run_dir/sort.log" 2>&1
cp artifacts/task17/{raw.jpg,latest.json} "$run_dir/" 2>/dev/null || true
grep -v '^{' "$run_dir/sort.log" | grep -v '^\[INFO\]' | grep -v 'I2C error' || true
echo "I2C readback errors: $(grep -c 'I2C error' "$run_dir/sort.log" || true)"
# sort grasps once, at frame 5; without the colour in that frame it exits without moving.
if ! grep -q '^{"frame": 5' "$run_dir/sort.log" || \
   ! grep '^{"frame": 5' "$run_dir/sort.log" | grep -q "\"$color\""; then
  echo "No $color block in the grasp frame; the arm did not pick. Evidence: $run_dir" >&2
  exit 1
fi
echo "Done. Evidence: $run_dir"
