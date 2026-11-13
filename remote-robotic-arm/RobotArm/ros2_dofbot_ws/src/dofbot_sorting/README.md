# Sorting application contracts and substitutes

`dofbot_sorting` supplies the ROS contract harness and known-coordinate motion
executor for Issue #7. The pure executor validates every kinematics response
before crossing the injected actuator boundary; the Atlas process loads
`Arm_Lib` only through the explicit `sorting_motion` entrypoint.

Issue #26 adds the persistent coordinator control/storage boundary and a separate
FastAPI read-only query/ROS forwarding service. Start with
`python3 -m dofbot_sorting.backend_cli --help`; full initialization, installation,
API and Issue #9 integration instructions are in
[backend-api.md](../../../../../docs/backend-api.md).
The standalone control service stays unready without verified adapters and never
dispatches hardware. The in-memory substitutes below remain separate fixtures.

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

The no-motion substitute remains safe for CI. On Atlas, provide measured
parameters for the observation pose, bin points, heights, joint limits,
gripper angles and orientation, then run:

```bash
ros2 run dofbot_sorting sorting_motion --ros-args \
  --params-file /path/to/measured-motion.yaml
```

The YAML must supply `observation_joints_deg`, `joint_limits_deg`, each
`bin_<id>_mm` point, the three measured heights, gripper angles,
`observation_tolerance_deg`, `orientation_rpy_rad` and `move_duration_ms`. The
node has no safe hardware defaults. `observe` moves to the configured pose and
verifies servo readback after the motion interval. Every Arm_Lib pose or
gripper write waits `move_duration_ms` in the execution worker before the next
write or observation readback; the ROS executor remains available for stop
requests. This waits the commanded interval and does not independently prove
physical arrival. `sort` executes approaching,
gripping, lifting, transferring, releasing and returning-to-observe. A
kinematics timeout, device communication error or invalid readback is reported
as `unknown` when execution state cannot be established, and is never retried.
The motion node defaults to the root `/kinematics` service exposed by
`dofbot_moveit`; set `kinematics_service:=/sorting/kinematics` when using the
substitute endpoint. The course service retains its legacy tool-offset
compensation for targets below 0.2 m, so those heights and orientations require
G1/G2 measurement before physical use.

Set the client's motion timeout to cover the complete measured sequence and
kinematics/communication overhead. A sort sends nine timed servo-array writes,
including gripper commands: at 700 ms each, the motion intervals alone total
6.3 seconds, exceeding `SortingClient.motion()`'s default five-second timeout.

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
command id. A motion timeout, unknown result or invalid terminal response locks
motion admission for that client. Later motion calls, including retries with the
same id, return `failed/review_required` without sending a goal. A timeout also
releases pending ActionClient requests; this cleanup does not reopen admission,
cancel the remote goal or replay it. Status and control calls remain available.
The latch has no automatic reset. Callers must retain the unresolved result for
human review across client or process replacement; creating another client does
not establish the device state. Persistent batch recovery belongs to Issue #9.
Action cancellation is rejected: it is not a physical emergency stop.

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
| `motion_stop` | `std_srvs/Trigger` Service | Close admission for later motion goals; does not cancel or interrupt the active goal |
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
The course server populates `success/reason/joints` and retains the historical
`trial_service` alias. The application calls the checked `kinematics` service
via ROS and has no dependency on the native library.
