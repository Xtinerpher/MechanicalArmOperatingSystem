# Atlas validation record

Copy to `YYYY-MM-DD-<issue>-<commit>.md`. Do not mark unexecuted checks as passed.

Commit: REPLACE_WITH_FULL_TESTED_COMMIT_SHA
Software result: pending

## Environment and purpose

- Issue, operator, date:
- Atlas OS/ARM64, ROS Humble, Conda/Python:
- Native library versions and `ldd` output:
- Camera, arm, model/calibration identifiers:
- Change/risk and expected outcome:

## Software evidence

Run `bash scripts/atlas/checks.sh /absolute/path/to/ros2_dofbot_ws` in a **clean candidate workspace**.
For an existing course workspace, preserve its installation and validate a separate copy first.
Link commands, exit codes and `evidence/` logs. Change `Software result: pending` to
`Software result: passed` only after full build, tests and model smoke checks pass.
Record the full software commit tested; the release may subsequently add this record
but must keep the deployable source/tools unchanged.

## Physical acceptance (manual and separate)

| Requirement / case | Expected | Observed | Evidence |
| --- | --- | --- | --- |
| F1 vision | | | |
| F2 physical sorting | | | |
| F3 records / Web | | | |
| F4 stop / failure handling | | | |

Record placement independently of `MotionStatus`; note skips, safety stops and reasons.
Use `not run — reason` for cases outside this change; software success alone is not physical acceptance.

## Review and recovery

- Independent reviewer for high-risk changes:
- Limitations and unresolved failures:
- Known previous version / rollback evidence:
