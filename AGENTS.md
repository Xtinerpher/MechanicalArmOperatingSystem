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

### 视觉扫描接口与负责人

修改视觉或消费扫描结果前，先读 [视觉扫描接口契约](docs/vision-scan-contract.md)、`docs/需求报告.md` 第六节及 ADR-0001，并核对 `dofbot_info/srv/Scan.srv`、`dofbot_info/msg/Detection.msg` 和实际客户端。

- 徐笑岩（用户）现负责视觉识别；徐浩然负责标定、定位与任务协调；刘凡瑜负责动作执行。Web／记录调整后的负责人姓名待确认，不继续指派给用户，也不推定其他成员接任。
- 沿用 `/sorting/scan`；正式视觉归 `dofbot_sorting`，公共类型归 `dofbot_info`。视觉独占相机，返回候选和图像引用，不选择目标、不换算基座坐标、不调用动作驱动、不写运行数据库。
- 用户确认保留本地压缩包的透视校正流程；输出撤销模型缩放和补边后使用校正图坐标，标注图使用同帧校正空间，原图单独保存。框为 `int64[4]` 的 `[left,top,right,bottom]`，左上包含、右下不包含；帧内候选编号唯一，同色多个候选保留。
- 状态沿用 `OK/CAPTURE_ERROR/INFERENCE_ERROR/IMAGE_SAVE_ERROR`。正常空检测为 `OK` 加空列表，仍保存图像，不代表批次完成；通信超时不自动重发。图像走文件引用，不新增 `method`、`no_target` 状态或图像字节字段。
- 空间版本命名、框取整、共享目录、元数据和阈值细则需相关成员审阅。定位尚未标定，不把像素输出写为已具备毫米定位或抓取能力。相机配置和扫描预算以联调记录为准。
- `vision/`、`tests/vision/`、`docs/vision/` 保存既有离线核心、测试和训练部署记录，不是新的正式 ROS 包。模型、数据、环境和日志不入 Git；后续按契约将必要核心接入 `dofbot_sorting`。
- 本次整体整合已获用户授权，在独立 `codex/project-integration` 工作树进行本地合并、适配和必要提交；不读取 main 内容，不推送、不改 CI/CD 或已有数据库、不操作实体设备。定位、运动学和抓放优先以本地压缩包为准。全部由 Codex 完成，阶段后更新项目文档根 projects.md。

### Issue tracker
Use GitHub Issues. See `docs/agents/issue-tracker.md`.

### Triage labels
Use `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, and `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs
Use the single-context layout. See `docs/agents/domain.md`.
