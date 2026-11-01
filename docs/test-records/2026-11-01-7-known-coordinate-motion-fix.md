# Issue #7 software validation follow-up

Commit set: `382113c`, `5e237b4`, `841fe7b`
Candidate base: `a5190e6adfa6c0ff4ea5a837affb558285e268e6`
Software result: passed on Atlas; physical acceptance remains partial

## Atlas software evidence

The candidate at `/home/HwHiAiUser/atlas-candidates/a5190e6adfa6c0ff4ea5a837affb558285e268e6`
was updated only for validation and retains the original files under
`/tmp/issue7-pre-fix-a5190e6-20261101`. Evidence is under the candidate's
`evidence/` directory and is bound to the three commits above.

- `dofbot_info`, `dofbot_moveit`, and `dofbot_sorting` built on ARM64 Atlas with ROS Humble.
- `dofbot_sorting`: 42/42 tests passed.
- Colcon aggregate: 60 tests, 0 errors, 0 failures, 2 skipped.
- `dofbot_moveit`: 6/6 lint/dependency tests passed.
- URDF model smoke passed; native library and server `ldd` checks had no missing dependencies.
- The offline package schema test uses the repository ROS schema catalog and no network dependency.

The repaired ROS runtime paths cover worker completion, stop-service execution while a
device worker is waiting, substitute shutdown, and the final sort feedback sequence.

## Still deferred

- Atlas supervised physical observe and known-coordinate pick/place, including actual placement logs.
- Measured IK height, orientation, tool offset, joint readback tolerance, and gripper limits. The course IK still has its documented low-height compensation and high-target roll behavior.
- Supervised physical stop/failure handling with real Arm_Lib state; `motion_stop` is a coordination stop and does not act as an emergency stop.
- Independent lifecycle child-process timing remains a non-blocking test stability concern; this Ticket did not change lifecycle management.

`MotionStatus=completed` remains control-sequence completion only. Issue #7 stays partial until the physical and IK evidence is recorded.
