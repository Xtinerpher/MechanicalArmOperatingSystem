# Atlas validation record

Commit: pending — uncommitted review fixes based on `3470cd94f14b0e43e5d28b4b0a404ae7a29cf8a2`, identified by the source manifest below
Software result: partial — local/container checks passed for the recorded snapshots; Atlas and physical checks not run

## Environment and purpose

- Issue, operator, date: #7, Codex, 2026-10-29; software evidence corrected on 2026-10-30
- Host checks: Python 3.10; cached ROS Humble dependency image `sha256:528dcec7129d5d9ddd09f119b599dd06372d0d166995e9206b76318c046e93e8`
- Native library versions and `ldd` output: not run; this change does not load `Arm_Lib` in CI
- Camera, arm, model/calibration identifiers: not run on Atlas
- Change/risk and expected outcome: known-coordinate observe/sort Action, checked kinematics boundary, servo adapter with phase waits, duplicate/unknown/stop gates

## Software evidence

The earlier record's reference to `artifacts/ros/` did not support its 38/38
claim: `artifacts/ros/test.log` contains 37 passed and one failed stop-service
test. The later successful terminal runs had not been saved there. That failed
log and `test-result.log` remain unchanged. The retained
`artifacts/ros/container-build.log` also records a failed fresh dependency build
caused by rosdep SSL EOF. Neither failure is counted as a passing run.

New checks on 2026-10-30 use the cached Humble dependency image above with
`--network none`. Selected source files are copied from separate immutable
snapshots and their SHA-256 values verified inside the container before running
the unchanged `scripts/ci/ros_checks.sh`. This validates source build, package
tests and smoke checks with the cached dependencies; it does not establish that
fresh Dockerfile dependency downloads now work. Each evidence directory retains
`provenance.json`, `worktree.patch`, `validate.sh`, `run-command.sh`, full
`run.log`, build/test/lint logs, `test-result.log`, package versions and an exit
status. Generated evidence remains outside Git.

| Snapshot | Identity | Result | Evidence directory |
| --- | --- | --- | --- |
| Previous implementation | Exact commit `e50d608c282962b45c0192e91a25a5f97e961660`, extracted with `git archive` | Application 38/38; colcon aggregate 42, zero errors/failures/skips; interface lint, no-motion Action/Service smoke and model smoke passed; exit 0 | `artifacts/ros/issue7-20261030/e50d608/` |
| Earlier uncommitted timeout/error fixes, before the phase-wait repair | Base commit above plus this directory's saved patch and manifest | Application 40/40; colcon aggregate 44, zero errors/failures/skips; interface lint, no-motion Action/Service smoke and model smoke passed; exit 0 | `artifacts/ros/issue7-20261030/worktree/` |
| Current uncommitted review fixes, including phase waits | Base commit above plus the saved patch and source manifest below | Application 42/42; colcon aggregate 46, zero errors/failures/skips; interface lint, no-motion Action/Service smoke and model smoke passed; exit 0 | `artifacts/ros/issue7-20261030/worktree-stage-completion/` |

The current snapshot's `provenance.json` records every selected source file,
its digest, the base SHA and image ID. Source-manifest SHA-256:
`d56fd30065518600136f99c6035fc17eb1bc88acc94700342743b00efb9f6b42`.
Saved source-patch SHA-256:
`6a8459ee66fbd176b1c5636d7a37977a79699aff1e248d60ebc449313331d917`.
The evidence document is outside the tested ROS/build inputs, so this update
does not change that snapshot. The current directory also retains application
JUnit XML, runtime versions and these host results:

- Focused motion tests: 16/16 passed, including delayed-device sequencing, observation readback, device exception-code and stop-latch regressions.
- Full host package discovery: 42 tests, 23 passed and 19 skipped because ROS/schema dependencies are only available in the container. All 42 ran in the container.
- `python3 scripts/ci/fast_checks.py`: passed; ShellCheck is unavailable locally and was not run.
- `python3 -m unittest discover -s tests -v`: 36/36 passed.
- `py_compile` of application and test modules, and `git diff --check`: passed.

The historical 38-test snapshot predates the client timeout lock. The earlier
40-test result covers blocked new/replayed goals after result or acceptance
timeout, late completion, peer unknown and invalid terminal responses, while
status queries remain available. The current 42-test result also covers delayed
servo/gripper targets and observation readback after the motion interval. A
single-threaded ROS executor test holds the actuator worker until released and
verifies that the stop service responds during the wait, the active action does
not finish early, and later goals are blocked.

The phase-wait finding was independently reproduced with a delayed device:
before the repair, nine 700 ms writes completed in 0.184 ms, overwrote eight
unfinished targets and reported `completed`; observation from another pose
reported `observation_pose_mismatch` while still moving. After the repair, sort
took 6308.574 ms with no overwritten or pending target, and observation took
700.978 ms and completed. Each Arm_Lib write now waits its configured duration
in the existing worker before the next stage or observation readback. Delayed
device regressions failed against the earlier implementation and pass with the
repair. Reproduction and red/green logs are retained under
`artifacts/ros/issue7-20261030/stage-completion/`.
The current source snapshot, full validation logs and reproduction evidence are
also retained in
`artifacts/ros/issue7-20261030-stage-completion-evidence.tar.gz`, with an adjacent
`.sha256` checksum. The earlier evidence archive is preserved separately.

Waiting the commanded interval does not independently prove physical arrival.
Sort has nine timed writes: at 700 ms each, allow at least 6.3 seconds plus
kinematics/communication overhead in the caller's total timeout. This exceeds
the client's default five seconds; the caller must set a measured timeout for
its configuration. These Docker checks use device substitutes
and do not establish real joint, tool-offset, height, placement or `Arm_Lib`
behavior.

## Hosted CI follow-up: feedback/result ordering

GitHub run [40990432535](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/actions/runs/40990432535)
tested feature HEAD `fa298d35ebdbfb65d2d11d8f28b14e64c60d9a1b`
after the approved history-only rebase. Fast checks passed, but the application
suite had 41 passed and one failure in
`test_motion_action_node_executes_sort_sequence_over_dds`: the result arrived
before the client had consumed the last phase feedback. This is a failed hosted
run, not evidence that the PR checks have passed.

Humble's ActionClient removes the goal's feedback callback when the result
request completes; consuming the result does not establish that all earlier
feedback was dispatched. The unchanged test reproduced four failures in 40
runs. The sort test now keeps its fast substitute's last movement pending until
the client receives the returning-to-observe feedback, with a bounded two-second
Event wait. It still exercises `SortingClient.motion()`, checks all six running
phases in order and verifies their command IDs. It does not add a fixed delay,
weaken the phase assertion or change production motion/client behavior. The
updated test passed 40/40 repeated runs.

The latest source snapshot is based on that HEAD plus the test-only patch.
All 60 selected source files are recorded in
`artifacts/ros/github-40990432535/feedback-fix/provenance.json`; source-manifest
SHA-256: `b7bf2238b9f0f3b3cff2ac63b67552f508825dc39d8a7e8702d70afcee89dc86`.
The first full cached-image run had 41 passed and one unrelated failure in the
unchanged lifecycle interruption test. Its logs and exit 1 remain under
`artifacts/ros/github-40990432535/feedback-fix/`. Repeating the same immutable
source snapshot passed application 42/42, colcon aggregate 46 with zero
errors/failures/skips, interface lint, Action/Service and model smoke; exit 0.
Those complete logs remain under `feedback-fix-rerun/` in the same parent
directory. Fast checks, workflow tests 36/36, py_compile and diff checks passed;
local ShellCheck remains unavailable.

The lifecycle failure is still unresolved: an independent 20-run loop of the
unchanged lifecycle test had three failures because the child PID still existed
after the smoke process returned. No lifecycle or process-management code was
modified in this follow-up, and the passing rerun does not establish that this
separate instability is fixed. The hosted failure log, repeat-loop scripts and
before/after logs are retained under
`artifacts/ros/github-40990432535/`. A future push needs its own hosted CI result;
the local rerun and the earlier 42/42 snapshot do not replace it.

## Physical acceptance (manual and separate)

| Requirement / case | Expected | Observed | Evidence |
| --- | --- | --- | --- |
| F1 vision | Existing vision chain remains available | not run — outside this change and no Atlas session | none |
| F2 physical sorting | Supervised known-coordinate observation and pick/place with placement recorded separately | not run — no Atlas hardware session | none |
| F3 records / Web | Issue #7 motion result is traceable | substitute/Docker contracts only | current snapshot evidence directory above |
| F4 stop / failure handling | Stop and uncertain-device paths are supervised and logged | pure and DDS substitute tests only; physical injection not run | `test_motion.py`, `test_ros_runtime.py`, current snapshot logs |

`MotionStatus=completed` is control-sequence completion only. Actual placement must be recorded by the observer.

## Review and recovery

- Independent review: separate spec and standards reviewers checked the uncommitted software fixes against base `9937c22`, focusing on the delta from `3470cd9`; no new actionable code finding remained. The reviewers did not execute hardware tests.
- Limitations and unresolved failures: course IK retains its legacy low-height tool compensation and high-target orientation behavior; measured heights, orientation, and tool offset require G1/G2 Atlas validation. `motion_stop` closes admission for later goals but does not interrupt the active physical sequence or serve as an emergency stop. The client unknown/timeout latch is in memory; persistent batch/restart recovery remains Issue #9 work. Fresh dependency download failure remains separate from the cached-image results.
- Deferred acceptance: Atlas software and supervised physical checks remain unrun at the user's direction. Issue #7 stays open and its hardware acceptance checkbox remains unchecked; the local results do not make the Ticket fully accepted.
- Known previous version / rollback evidence: base tree `9937c22`; no physical rollback run.
