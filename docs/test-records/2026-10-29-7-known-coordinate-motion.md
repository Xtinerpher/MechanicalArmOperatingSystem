# Atlas validation record

Commit: `e50d608c282962b45c0192e91a25a5f97e961660` (software tree covered by the code fix; this evidence record follows)
Software result: partial — application checks passed; Atlas and physical checks not run

## Environment and purpose

- Issue, operator, date: #7, Codex, 2026-10-29
- Host checks: Python 3.x pure tests; pinned ROS Humble Docker image from `ci/ros-base-image.txt`
- Native library versions and `ldd` output: not run; this change does not load `Arm_Lib` in CI
- Camera, arm, model/calibration identifiers: not run on Atlas
- Change/risk and expected outcome: known-coordinate observe/sort Action, checked kinematics boundary, servo adapter, duplicate/unknown/stop gates

## Software evidence

- `PYTHONPATH=remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting python3 -m unittest discover -s remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/test -p 'test_motion.py'`: passed (13 tests).
- `python3 -m py_compile remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/dofbot_sorting/*.py` and `git diff --check`: passed.
- The pinned Humble package check passed with `dofbot_sorting` at 38/38 tests, including the real ROS kinematics callback-group path and the `motion_stop` Service; no-motion Action/Service smoke and URDF model smoke were also run in the existing image. Logs are under ignored `artifacts/ros/`.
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
- Limitations and unresolved failures: course IK retains its legacy low-height tool compensation and high-target orientation behavior; measured heights, orientation, and tool offset require G1/G2 Atlas validation. `motion_stop` closes admission for later goals but does not interrupt the active physical sequence or serve as an emergency stop. The `sorting_motion` node requires measured motion parameters and drains its worker on teardown.
- Known previous version / rollback evidence: base tree `9937c22`; no physical rollback run.
