# Git, CI, CD, and DevOps

This repository uses a lightweight Feature Branch/GitHub Flow. The course project has one GitHub repository and one physical Atlas environment. The workflow keeps software changes reviewable while keeping real-arm actions under human control.

## Git Workflow

`main` is the canonical, releasable branch. The remote already has `origin/main`; the local checkout currently uses `master` at the same initial commit. Rename the local branch and configure GitHub's default branch before the first formal feature. Do not mix that repository administration with an unrelated code change.

Create one short-lived branch per GitHub Issue:

```text
feat/<issue>-<slug>
fix/<issue>-<slug>
docs/<issue>-<slug>
chore/<issue>-<slug>
```

Open a PR for every change. Protect `main`, require the `ci-gate` check, prohibit direct and force pushes, and delete merged branches. Use squash merge for a one-ticket change; keep separate commits when each commit is independently useful. Use `type: imperative summary` commit subjects. Complex bodies follow **Problem → Solution → Implications** and record alternatives, trade-offs, and surprising consequences. Tag validated milestones, for example `v0.1.0`; do not add `develop`, `release/*`, or `hotfix/*` branches unless parallel supported versions create a real need. Forking is out of scope for this internal course project; the nested `remote-robotic-arm/dlib` repository keeps its own upstream history.

## Risk Gates

| Risk | Examples | Merge evidence |
| --- | --- | --- |
| Low | Docs, read-only tools, tests | Fast CI and author review |
| Medium | Vision logic, ROS nodes, simulation, non-actuator algorithms | Fast CI, ROS CI, and simulation result |
| High | Joint or pose commands, drivers, limits, calibration, coordinate transforms used for motion, stop/recovery logic | All software checks, another reviewer, and supervised Atlas evidence |

Use `risk:low`, `risk:medium`, or `risk:high` with the PR template. Keep `ready-for-human` for triage ownership. A high-risk PR links an Atlas record under `docs/test-records/YYYY-MM-DD-<issue>-<commit>.md` or its Issue. `MotionStatus=completed` records the control sequence only; the observer records physical placement separately.

## CI Stages

CI runs in `.github/workflows/ci.yml` with three jobs: `fast-checks`, `ros-build-test`, and `ci-gate`. Only `ci-gate` is a required branch check. The workflow detects changed paths so a documentation PR can report the ROS job as not applicable without leaving a required check pending. Pull requests run CI, pushes to `main` recheck the merged result, and `workflow_dispatch` supports a manual run.

1. **Fast checks:** Run on every PR in a GitHub-hosted runner. Check Markdown, shell syntax, and real pure-logic tests. Keep this job short and deterministic.
2. **ROS package checks:** Run when `remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/**` or its environment files change. A fixed ROS 2 Humble CI container installs dependencies from `package.xml`/`rosdep`, then runs `colcon build`, `colcon test`, `colcon test-result`, lint, and headless launch checks.
3. **Atlas software validation:** Run manually on the Atlas host with `setenv.sh`. Confirm ARM64, Conda, ROS, native libraries, and logs. A self-hosted Atlas Runner is not part of the current plan.
4. **Physical acceptance:** A person supervises motion, safety, F1–F4 tests, and actual placement. This is an acceptance gate, not an unattended CI job.

The CI container and Atlas must share the ROS distribution, dependency manifest, commands, and test meanings. They cannot be identical: GitHub is normally x86, while Atlas is ARM64 and owns the camera, servo, USB, and `Arm_Lib` boundary. CI results, Atlas results, and physical results stay separate.

Save complete build, test, lint, and simulation logs for failed jobs; save `colcon test-result` for every ROS job. Keep successful summaries and artifacts for about 30 days. Do not commit generated `build/`, `install/`, or `log/` output.

## Future Software CD

The current delivery path is manual: download a GitHub Release Asset on Atlas and run `deploy.sh`. The future path is a GitHub-hosted Runner calling that script over SSH after approval in the protected `atlas-software` Environment. If network access is unavailable, retain the manual path. Do not use an Atlas pull agent or an unattended hardware Runner.

Deploy Atlas software separately from future demo-computer software. The first package is a versioned source archive; Atlas builds it for ARM64. A release manifest records the tag, component commits, ROS distro, SHA-256, and Atlas test record. Keep releases in versioned directories with `current` and `previous` links. The deploy account has no unnecessary sudo or actuator permission.

`deploy.sh` verifies the checksum, extracts to a temporary directory, builds and tests there, runs a no-motion smoke test, and switches `current` only after success. A failed deployment leaves the previous version intact. `rollback --to <version>` restores a known package and repeats the smoke test. The script never starts real-arm motion. Add `systemd` for stable long-running services later; it is not required for early manual launch and debugging.

Before the first automated deployment, manually install two harmless software versions and perform a rollback. Deployments use protected tags or manual workflow approval; PR jobs never receive Atlas SSH credentials.

## DevOps Measures and Tools

Use CALMS as a checklist: shared ownership and review (**Culture**), GitHub Actions and repeatable scripts (**Automation**), small reversible changes (**Lean**), delivery and robot evidence (**Measurement**), and Issues, logs, decisions, and retrospectives (**Sharing**).

`DORA-lite` is project shorthand, not an official standard. Track PR lead time, CI/ROS pass rate, failed-change rate, recovery time, F1–F4 results, pick/place outcomes, skips, and safety stops. Do not use arm speed as a delivery metric. A full dashboard is deferred until 10–20 valid changes exist, a repeated bottleneck appears, or software CD becomes stable. Until then, Issues, PRs, CI artifacts, and Atlas records are the source of truth.

## Implementation Order

Write and review this policy first. Then add the fixed CI container and fast checks, enable ROS CI after its environment is stable, validate Atlas records, and only then implement the manual deployment script. Add protected SSH CD after the script and rollback have been tested. Do not create workflow files, deployment scripts, or remote settings until their implementation is reviewed against this document.

## Sources

- [Comparing Git workflows](https://www.atlassian.com/git/tutorials/comparing-workflows), [Feature Branch](https://www.atlassian.com/git/tutorials/comparing-workflows/feature-branch-workflow), [Gitflow](https://www.atlassian.com/git/tutorials/comparing-workflows/gitflow-workflow), and [Forking](https://www.atlassian.com/git/tutorials/comparing-workflows/forking-workflow).
- [DevOps principles](https://www.atlassian.com/devops/principles), [frameworks](https://www.atlassian.com/devops/frameworks), and [tools](https://www.atlassian.com/devops/tools).
