# Atlas validation record

Commit: `4c673c4e41a4c5961857a0b711654ae3cebcc615` (software tree tested before this documentation-only commit)
Software result: partial — application checks passed; Atlas and physical checks not run

## Environment and purpose

- Issue, operator, date: #7, Codex, 2026-10-29
- Host checks: Python 3.x pure tests; pinned ROS Humble Docker image from `ci/ros-base-image.txt`
- Native library versions and `ldd` output: not run; this change does not load `Arm_Lib` in CI
- Camera, arm, model/calibration identifiers: not run on Atlas
- Change/risk and expected outcome: known-coordinate observe/sort Action, checked kinematics boundary, servo adapter, duplicate/unknown/stop gates

## Software evidence

- `PYTHONPATH=remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting python3 -m unittest discover -s remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/test -p 'test_motion.py'`: passed (12 tests).
- `python3 -m py_compile remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/dofbot_sorting/*.py` and `git diff --check`: passed.
- `bash scripts/ci/run_ros.sh`: passed after the final DDS sort-test adjustment; the pinned Humble build passed, `dofbot_info` lint passed, `dofbot_sorting` ran 35/35 tests, no-motion Action/Service smoke passed, and URDF model smoke passed. Logs are under ignored `artifacts/ros/`.
- The Docker checks use substitutes and do not establish real joint, tool-offset, height, placement, or `Arm_Lib` behavior.

## Physical acceptance (manual and separate)

| Requirement / case | Expected | Observed | Evidence |
| --- | --- | --- | --- |
| F1 vision | Existing vision chain remains available | not run — outside this change and no Atlas session | none |
| F2 physical sorting | Supervised known-coordinate observation and pick/place with placement recorded separately | not run — no Atlas hardware session | none |
| F3 records / Web | Issue #7 motion result is traceable | substitute/Docker contracts only | `artifacts/ros/test.log` after rerun |
| F4 stop / failure handling | Stop and uncertain-device paths are supervised and logged | pure substitute tests only; physical injection not run | `test_motion.py` |

`MotionStatus=completed` is control-sequence completion only. Actual placement must be recorded by the observer.

## Review and recovery

- Independent review: spec and standards review completed for the working tree.
- Limitations and unresolved failures: course IK retains its legacy low-height tool compensation; measured heights, orientation, and tool offset require G1/G2 Atlas validation. `request_stop()` is an executor seam for the future coordinator; no independent emergency-stop ROS endpoint is introduced. The `sorting_motion` node requires measured motion parameters and drains its worker on teardown.
- Known previous version / rollback evidence: base tree `9937c22`; no physical rollback run.
