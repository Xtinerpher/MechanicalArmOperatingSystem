# Sorting application contracts and substitutes

`dofbot_sorting` supplies the no-motion ROS contract harness for Issue #6. It
uses generated `dofbot_info` types so application clients can be checked before
camera, inference, kinematics and actuator implementations are available.

```bash
# From a workspace built with Humble and sourced install/setup.bash:
ros2 run dofbot_sorting sorting_smoke
# Keep the substitute endpoints running for manual ROS calls:
ros2 run dofbot_sorting sorting_substitute
ros2 action send_goal /sorting/motion dofbot_info/action/Motion \
  '{command_id: observe-1, action: observe}' --feedback
ros2 service call /sorting/scan dofbot_info/srv/Scan \
  '{batch_id: batch-1, scan_id: scan-1}'
```

From the repository root, run `bash scripts/ci/run_ros.sh` for the pinned Humble
Docker build, package tests and installed process smoke. It builds only
`dofbot_info` and `dofbot_sorting`; model display uses course resources without
loading the ARM64 library. Tests run with network access disabled and a cached
ROS XML schema. Package and ROS logs are saved under ignored `artifacts/ros/`.

For the pure Python boundary without ROS:

```bash
PYTHONPATH=remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting \
  python3 -m dofbot_sorting --outcome timeout
```

The ROS client is sequential and owns its node/executor. Call `close()` after
use. Service discovery failure raises `ServiceUnavailable`; an accepted request
whose result is late raises `RequestTimeout`. Neither causes automatic replay.
The motion client returns typed `failed/service_unavailable` or `unknown/timeout`
statuses. Invalid terminal responses, including uncorrelated or empty results
after a peer callback fails, become `unknown/invalid_result` with the requested
command id. A timeout releases the local ActionClient and the next call discovers
the server again; it does not cancel or replay the remote goal. Action cancellation
is rejected: it is not a physical emergency stop.

`SubstituteSortingNode` accepts configured motion outcomes, per-id service/action
delays and initial review batches. ROS timers provide delays while callbacks can
still answer state queries. The standalone process settles pending requests on
SIGINT/SIGTERM before closing DDS. Embedded callers must wait for the future from
`node.stop()` while its executor still runs, then shut the executor down.
Batch records and command deduplication are held only
in memory. This harness does not coordinate scans and motion, enforce browser
expiry, recover after restart, or persist records; those are Issue #9 work.
Image references beginning with `substitute://` identify fixtures, not saved
image evidence. `completed` is a simulated control result, never physical placement.

## Vision implementation (#8)

`sorting_vision` provides fresh capture, YOLOv5s preprocessing/postprocessing and
PNG evidence through the same `Scan` contract. `sorting_vision_check` runs that
pipeline on a fixed image with either a model or fixture predictions. See
[VISION.md](VISION.md) for runnable commands, the exact tensor/calibration
contract, resource retrieval and pending Atlas acceptance. The caller must first
confirm the calibrated observing pose by readback; the vision node has no motor
access. Run it separately from the substitute endpoint.

## Wire contract

| Endpoint under `/sorting` | Generated type | Meaning |
| --- | --- | --- |
| `scan` | `Scan` Service | Batch/scan ids, candidate list, scan outcome and image references |
| `motion` | `Motion` Action | Unique command id, `observe` or `sort`, feedback and terminal status |
| `kinematics` | `Kinemarics` Service | Substitute for the course `trial_service`; metres in, checked servo degrees out |
| `batch_control` | `BatchControl` Service | `start`, `stop`, `close_review`, session and review note |
| `batch_status` | `BatchStatus` Service | Query id; empty id selects the latest batch; `found=false` means absent |
| `session_heartbeat` | `SessionHeartbeat` Service | Forward a real browser heartbeat for a batch/session pair |

`Detection.bbox_px` is `[left, top, right, bottom]` with the right/bottom excluded,
in the named calibration image space. Colors are `red`, `green`, `blue`, `yellow`;
scores are in `[0,1]`. Scan outcomes are `OK`, `CAPTURE_ERROR`, `INFERENCE_ERROR`,
`IMAGE_SAVE_ERROR`. Empty detection lists are valid and do not finish a batch.

ROS represents optional `pick_mm` as a bounded sequence: `[]` for `observe`, one
`PointMm` for `sort`. Coordinates are base-frame millimetres; they are not ROS
geometry metres. Sort bins are `harmful`, `kitchen`, `recyclable`, `other`.
Action states are `accepted`, `running`, `completed`, `failed`, `unknown`;
failures/unknown results carry reasons. Phase names are `approaching`, `gripping`,
`lifting`, `transferring`, `releasing`, `returning_to_observe`.

Batch states are `running`, `stopping`, `completed`, `completed_with_skips`,
`stopped`, `needs_review`. Target states in `BatchEvent` are `pending`,
`processing`, `completed`, `failed`, `skipped`, `unknown`. Event scope is `batch`
or `target`; target events require `target_id`. Event times are timezone-aware
ISO 8601 strings. The id and reason rules are defined in the main Spec.

All nodes using the extended `Kinemarics` service must rebuild together. Its new
`joints` array has five pose joints in servo degrees; gripper control is separate.
The default `success=false` prevents old servers from claiming a checked solution.
The real course server will populate `success/reason/joints` in Issue #7; this
ticket changes the interface and substitute only. The application calls the course
service via ROS and has no dependency on its native library.
