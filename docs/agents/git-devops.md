# Git, CI, CD, and DevOps

This repository uses a lightweight Feature Branch/GitHub Flow. The course project has one GitHub repository and one physical Atlas environment. The workflow keeps software changes reviewable while keeping real-arm actions under human control.

Implementation and activation steps are in [workflow setup](../workflow-setup.md).
Workflow PR #5 is merged, main ROS CI passed, and `ROS_CI_ENABLED=true` is configured.
Local Docker validation is recorded in the setup guide; administrator settings and Atlas
acceptance still require their own evidence in Issue #4. [ADR 0003](../adr/0003-layered-ci-and-manual-delivery.md)
records the accepted legacy-library boundary.

## Git Workflow

`main` is the canonical, releasable branch. Verify local and remote branch state during setup; the working checkout may be a documentation or feature branch. Rename the legacy local `master` when present and configure GitHub's default branch separately from unrelated code changes. Enable the required check only after its first successful run.

Create one short-lived branch per GitHub Issue:

```text
feat/<issue>-<slug>
fix/<issue>-<slug>
docs/<issue>-<slug>
chore/<issue>-<slug>
```

Open a PR for every change. Protect `main`, require the `ci-gate` check, prohibit direct and force pushes, and delete merged branches. Use squash merge for a one-ticket change; keep separate commits when each commit is independently useful. Use `type: imperative summary` commit subjects. Complex bodies follow **Problem → Solution → Implications** and record alternatives, trade-offs, and surprising consequences. Tag validated milestones, for example `v0.1.0`; do not add `develop`, `release/*`, or `hotfix/*` branches unless parallel supported versions create a real need. Forking is out of scope for this internal course project; the nested `remote-robotic-arm/dlib` repository keeps its own upstream history.

Ask the user to approve branch creation, commits, pushes and merges with concrete names,
changes and validation. Merge approval includes automatic deletion of that PR's remote
branch; local branch deletion requires separate approval. The owner configures repository
settings and protection; collaborators can create missing labels independently.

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
2. **ROS interface/model checks:** Enable `ROS_CI_ENABLED` after a digest-pinned Humble container passes rehearsal. Changes to the workspace or CI inputs select this job. It installs interface dependencies via `package.xml`/`rosdep`, builds/tests `dofbot_info`, saves `colcon test-result`, and checks headless model publications. It registers model resources without building the legacy ARM64 executable. This is model display, not physics simulation or full-workspace verification.
3. **Atlas software validation:** In a fresh Conda shell, run `scripts/atlas/checks.sh` against a clean candidate workspace. The legacy `setenv.sh` sources the course overlay and is for course experiments, not versioned validation. Confirm ARM64, Humble, native libraries, and logs. A self-hosted Atlas Runner is not part of the current plan.
4. **Physical acceptance:** A person supervises motion, safety, F1–F4 tests, and actual placement. This is an acceptance gate, not an unattended CI job.

The CI container and Atlas must share the ROS distribution, dependency manifest, commands, and test meanings. They cannot be identical: GitHub is normally x86, while Atlas is ARM64 and owns the camera, servo, USB, and `Arm_Lib` boundary. CI results, Atlas results, and physical results stay separate.

Save complete build, test, lint, and simulation logs for failed jobs; save `colcon test-result` for every ROS job. Keep successful summaries and artifacts for about 30 days. Do not commit generated `build/`, `install/`, or `log/` output.

### Application checks and remaining validation

The minimum demo spec includes application CI and Atlas candidate validation in G1–G4.
Issue #6 now makes the Docker ROS job explicitly build/test `dofbot_info` and the
`dofbot_sorting` application package, run its no-motion ROS Service/Action smoke, and
preserve the legacy-library exclusion. These checks use fake ROS contracts and do not
prove real batch coordination, Web behavior, inference, or device execution.

Remaining work uses fake services and device adapters for the batch, vision
pre/postprocessing, and Web paths. Ordinary CI does not download model weights or run
`.om` inference. Atlas validates real inference and explicitly builds/tests both
`dofbot_sorting` and `dofbot_moveit` with their dependencies; selecting only
`dofbot_moveit` does not include the sibling application.

Vue sources and `package-lock.json` live under the application package's `web/` directory.
Use Node 22 LTS, a pinned Node/npm toolchain, and `npm ci` for local, Docker, and hosted
builds. CI saves `dist/` and its provenance; generated assets are not committed. Atlas
installs those assets with the application and serves them through FastAPI without Node.
FastAPI uses one Uvicorn worker and an in-process rclpy client with a separate executor
thread; test service failures, bounded waits, and lifecycle cleanup. A timed-out control
request must not be automatically replayed.

Extend path selection and `ci-gate` aggregation to cover application, frontend, lockfile,
dependency, and build-tool changes. Selected checks must succeed. Add Atlas checks for
frontend provenance, installed static assets, and Web/API communication with fake ROS
services without actuator access. These are implementation requirements, not evidence
that current workflow scripts already validate the application.

For the first demo, manually assemble a clean source snapshot with frontend assets from
successful CI for the same actual checkout SHA. Require candidate validation of the full
SHA, CI run, artifact SHA-256/file list, Node/npm versions, and lockfile digest. Record the
candidate directory, commands, environment, results, and separate model/calibration/config
versions and digests. Demonstrate that candidate; never substitute a course overlay or
another frontend build after validation. Archive accepted assets and evidence before CI
retention expires. Candidate integrity is required even though release/rollback is deferred.

### Review and evidence hygiene

For a multi-commit ticket, plan logical boundaries before the first commit and keep each
commit independently understandable and verifiable. Code review records the fixed base
SHA and exact tree under review; a history-only rewrite can reuse the behavioral review
when that tree is unchanged, but must recheck commit boundaries and intermediate tests.
Keep the feature HEAD, the PR merge-test SHA, and the squash merge SHA distinct in Issues,
PRs, and evidence. A passing check applies to the exact checkout SHA shown by its run.

## Future Software CD

Formal packaging, Release publication, installation switching, and two-version rollback are a milestone after the first demo, not G1–G5 completion requirements. The first release path, once rehearsed and enabled, is manual: approve a source-plus-frontend release, publish its reviewed draft, download its assets on Atlas and run `scripts/deploy.sh`. The future path is a GitHub-hosted Runner calling that script over SSH after approval in the protected `atlas-software` Environment. If network access is unavailable, retain the manual path. Do not use an Atlas pull agent or an unattended hardware Runner.

The current architecture runs online services on Atlas; the demo computer is a browser, not a deployment unit. The current packaging script only archives Git sources. Before releasing the Web application, extend it to include and validate the CI-built frontend already tested on Atlas. ROS sources are built on Atlas for ARM64; Vue is not rebuilt there. Extend the manifest's tag, source/tested commits, ROS distro, architecture and Atlas record with the frontend build commit, CI run, artifact checksum, Node/npm versions and lockfile digest. A companion SHA-256 verifies the complete archive. If a later commit only records evidence, prove all deployable inputs unchanged and retain the original tested assets. Keep releases in versioned directories with `current` and `previous` links. The deploy account has no unnecessary sudo or actuator permission.

`scripts/deploy.sh` verifies the checksum and regular-file archive, builds/tests in the candidate's final version directory, and switches `current` after software checks. Post-switch smoke failure restores the old pointer. Failed candidates and logs remain for diagnosis. `rollback --to <version>` selects a validated package and repeats smoke checks. Stop existing tasks/services before installation; pointer switching does not restart running processes. The script never starts real-arm motion. Add service lifecycle management separately after manual delivery is validated.

Before the first automated deployment, manually install two harmless software versions and perform a rollback. Deployments use protected tags or manual workflow approval; PR jobs never receive Atlas SSH credentials.

## DevOps Measures and Tools

Use CALMS as a checklist: shared ownership and review (**Culture**), GitHub Actions and repeatable scripts (**Automation**), small reversible changes (**Lean**), delivery and robot evidence (**Measurement**), and Issues, logs, decisions, and retrospectives (**Sharing**).

`DORA-lite` is project shorthand, not an official standard. Track PR lead time, CI/ROS pass rate, failed-change rate, recovery time, F1–F4 results, pick/place outcomes, skips, and safety stops. Do not use arm speed as a delivery metric. A full dashboard is deferred until 10–20 valid changes exist, a repeated bottleneck appears, or software CD becomes stable. Until then, Issues, PRs, CI artifacts, and Atlas records are the source of truth.

## Implementation Order

Review policy and implementation separately. Source boundaries, fast CI, and the #6
interface/substitute checks are merged.
Pin the actual image and rehearse ROS checks on GitHub before enabling `ROS_CI_ENABLED`;
configure local Docker after the hosted workflow succeeds. The owner applies protection
and automatic remote branch deletion. Validate Atlas dependencies and rehearse two versions
plus rollback before enabling release, after the first-demo milestone. Implement the
remaining Web, Atlas candidate, and application integration checks with G1–G4. Course
development can use its existing symlink
workspace; formal demonstrations and F1–F4 acceptance use the validated candidate, while
formal releases use the validated version directory.
Add protected SSH CD only after a separate review.

## Sources

- [Comparing Git workflows](https://www.atlassian.com/git/tutorials/comparing-workflows), [Feature Branch](https://www.atlassian.com/git/tutorials/comparing-workflows/feature-branch-workflow), [Gitflow](https://www.atlassian.com/git/tutorials/comparing-workflows/gitflow-workflow), and [Forking](https://www.atlassian.com/git/tutorials/comparing-workflows/forking-workflow).
- [DevOps principles](https://www.atlassian.com/devops/principles), [frameworks](https://www.atlassian.com/devops/frameworks), and [tools](https://www.atlassian.com/devops/tools).
