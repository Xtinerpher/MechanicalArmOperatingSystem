# Repository Guidelines

## Project Structure
`docs/需求报告.md` defines behavior and F1-F4; `course-material/lessons/` contains procedures. Code is under `remote-robotic-arm/`: experiments in `RobotArm/arm_basic/`, `arm_cv/`; ROS packages in `RobotArm/ros2_dofbot_ws/src/`. Atlas is runtime; `build/`, `install/`, and `log/` are generated output.

## Development Workflow
Use `grill-with-docs` for unclear scope, `implement` for one-session changes, and `to-spec` then `to-tickets` for multi-session work. `wayfinder` resolves decisions. `implement` includes TDD/review; confirm the branch. Keep hardware tickets sequential; use `implement-spec` only for independent worktree-ready tickets. Use `triage` for issues, `diagnosing-bugs` for hard failures, and `prototype` for design questions. See `docs/agents/workflow.md`.

## Build, Test, and Run
For Atlas course experiments with ROS 2 Humble:

```bash
cd /home/HwHiAiUser/RobotArm/ros2_dofbot_ws
conda activate ros-arm-env
source /opt/ros/humble/setup.bash
colcon build --symlink-install --packages-up-to dofbot_moveit
source ./setenv.sh
colcon test --packages-up-to dofbot_moveit --event-handlers console_direct+
colcon test-result --verbose
ros2 launch dofbot_moveit dofbot_moveit.launch.py
```

For formal demos, F1-F4 and releases, use clean candidates with `scripts/atlas/checks.sh`; see `docs/workflow-setup.md`. Course `setenv.sh` loads the old workspace. Record physical placement separately.

## Style and Testing
Use four spaces and `snake_case` in Python; use `PascalCase` types and `snake_case` functions in C++. Test interfaces, state transitions, and coordinate conversions; name the device setup in hardware reports.

## Comments and Documentation
Write for future maintainers. Comments explain why: actionable TODOs, references/divergences, correctness arguments, debugging lessons, constant rationale, load-bearing choices, and alternatives. README order is what, why, use, install; show usage first. See `docs/agents/contributing.md`.

## Commits and Pull Requests
Use `type: imperative summary`. Complex bodies use Problem → Solution → Implications and record trade-offs. Keep commits coherent. Issues include environment, expected/actual behavior, reproduction steps, and attempts. PRs link the issue, explain why, flag review hotspots, and include behavior/test, hardware/simulation, and safety evidence. See `docs/agents/contributing.md`.

## Safety and Configuration
Stage task-specific paths; the remote tree may contain machine state and generated files. Keep credentials out of commits. Check the workspace before motion. `MotionStatus=completed` means only that the control sequence ended; record placement separately. Stop for human review when device state is uncertain.

## Git and DevOps
Use Feature Branch/GitHub Flow with protected `main`. See `docs/agents/git-devops.md` for CI, CD, risk gates, Atlas evidence, release, and rollback rules.
Obtain approval for branches, commits, pushes and merges. Merge approval includes automatic deletion of the PR's remote branch; local deletion needs separate approval.

## Agent skills

### Issue tracker
Use GitHub Issues. See `docs/agents/issue-tracker.md`.

### Triage labels
Use `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, and `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs
Use the single-context layout. See `docs/agents/domain.md`.
