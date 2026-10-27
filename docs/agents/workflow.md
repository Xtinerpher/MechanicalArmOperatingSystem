# Workflow and Skill Selection

## Choose by Scope

- **One-session feature, behavior or terms still unclear:** use `grill-with-docs`. It records settled domain terms and qualifying decisions. If the behavior is already settled and small, skip planning skills and use `implement` directly.
- **Multi-session build with a clear route:** use `to-spec`, then `to-tickets`. Review the proposed test seams, ticket size, and blocking edges. Implement one ticket in a fresh session, then close it before taking its dependents.
- **Multi-session effort with an unclear route:** use `wayfinder` for a bounded milestone. Its tickets resolve decisions only; they are not implementation tasks. Work one decision at a time. When the map clears, use `to-spec` to consolidate decisions, then `to-tickets` to create build tickets.

## Select Supporting Skills

- `implement` applies TDD and code review to one ticket and commits on the current branch. Confirm the intended branch before invoking it. Use `tdd` directly for one concrete behavior without a full spec; test at agreed, observable boundaries.
- `implement-spec` is an option only when tickets have correct dependency edges, can proceed independently, and the harness supports parallel worktrees. The single physical arm serializes hardware acceptance, so sequential `implement` sessions are the default here.
- Use `prototype` to answer a design question about behavior, such as batch stop/recovery states; use `diagnosing-bugs` for a specific hard failure that has a reproducible failing command. Use `triage` only for raw incoming issues, never tickets produced by `to-tickets`.
- Use `code-review` on an existing diff by naming its fixed base and spec. For safety-sensitive motion changes, prefer a fresh review session and verify each cited finding. Run `retro` after a session that exposed workflow or tooling friction; it proposes environment changes rather than code fixes.
- Use `research` when an external fact blocks a decision. Prefer primary documentation and record sources with the decision.

## Hardware Evidence

Run ROS 2 checks on Atlas in Humble. Existing course experiments use `remote-robotic-arm/RobotArm/ros2_dofbot_ws/setenv.sh`; clean candidates and versioned releases use `scripts/atlas/checks.sh` in a fresh Conda shell to avoid loading the course overlay. See [workflow setup](../workflow-setup.md) for activation and delivery. Keep local logic tests, ROS package checks, simulation, and physical acceptance as separate evidence. Test color/coordinate transforms and task-state transitions without hardware where possible; measure detector performance on Atlas and record physical placement separately from a completed motion sequence.

## References

- [AI Hero skills overview](https://www.aihero.dev/skills), [Wayfinder](https://www.aihero.dev/skills-wayfinder), [Grill with docs](https://www.aihero.dev/skills-grill-with-docs), [Implement](https://www.aihero.dev/skills-implement), [TDD](https://www.aihero.dev/skills-tdd), [Code review](https://www.aihero.dev/skills-code-review), [Implement spec](https://www.aihero.dev/skills-implement-spec), and [Retro](https://www.aihero.dev/skills-retro) explain the flow and each skill's limits.
- [ros2_control_demos](https://github.com/ros-controls/ros2_control_demos) separates bringup, robot descriptions, hardware components, and simulation examples. Borrow its testable hardware boundary; do not adopt its full controller stack without a requirement.
- [MoveIt 2](https://github.com/moveit/moveit2) and [MoveIt 2 tutorials](https://github.com/moveit/moveit2_tutorials) demonstrate distro-specific branches, reproducible `colcon` builds, and executable examples. The current `dofbot_moveit` package uses KDL and is not evidence that the full MoveIt framework is installed.
- [UR5 color pick-and-place example](https://github.com/Jpst01/ur5-pick-and-place-ros2) is a task-level analogue for camera-to-world sorting. Treat small similar repositories as design examples, not as safety or maintenance standards.
