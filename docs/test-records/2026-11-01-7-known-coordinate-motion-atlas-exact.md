# Issue #7 exact Atlas candidate validation

Candidate: `ae3deeec6cbed7ee53acf4f762f4f1b33463319d`
Archive SHA-256: `510e07f105c34bdacd75f663306f8d14af2d392266acc078bd52cf84c6604c2f`
Software result: partial — the exact candidate has one pre-existing lifecycle test failure; physical acceptance remains deferred

## Candidate and environment

- Candidate path: `/home/HwHiAiUser/atlas-candidates/ae3deeec6cbed7ee53acf4f762f4f1b33463319d`
- Host: `davinci-mini`, ARM64, Linux 5.10.0+
- ROS: Humble; Conda environment `ros-arm-env`; Python 3.10.11
- The candidate was reconstructed from the local `ae3deee` commit. The local and Atlas
  SHA-256 values match for `ros_motion.py`, `ros_substitute.py`, and `test_schema.py`.

## Software evidence

- `dofbot_info`, `dofbot_moveit`, and `dofbot_sorting` built successfully.
- `dofbot_moveit`: 6/6 lint and dependency tests passed.
- `dofbot_sorting`: 41/42 tests passed. The only failure was the unchanged
  `test_ros_lifecycle.RosLifecycleTests.test_interrupting_smoke_also_stops_its_substitute_child`,
  which reported that the substitute child PID was not observed before the five-second
  startup deadline.
- Colcon aggregate: 60 tests, 0 errors, 1 failure, 2 skipped; `colcon test-result`
  returned exit code 1.
- No-motion application smoke, URDF/model smoke, native library `ldd`, and server
  dependency checks passed.
- The offline ROS schema catalog was used; no real-arm process or actuator motion was
  started.

The full logs and exit summary are retained on Atlas under:

`/home/HwHiAiUser/atlas-candidates/ae3deeec6cbed7ee53acf4f762f4f1b33463319d/evidence/issue7-exact-*`

The lifecycle failure is a known timing-sensitive test outside this Ticket's motion
implementation. It remains visible in the evidence and is not counted as a passing
software gate; no lifecycle code was changed to hide or bypass it.

## Deferred acceptance

- Supervised Atlas observation and known-coordinate pick/place with actual placement logs.
- Measured IK heights, orientation, tool offset, joint readback tolerance, and gripper limits.
- Supervised physical stop and device-failure handling with real `Arm_Lib` state.

`MotionStatus=completed` remains control-sequence completion only. Issue #7 remains
partial until the physical and IK evidence is recorded.
