# 工作流搭建与使用

本指南连接 Issue、功能分支、PR、CI、Atlas 验证和人工交付。
决策见 [Git 与 DevOps](agents/git-devops.md)；旧原生库的边界见
[ADR 0003](adr/0003-layered-ci-and-manual-delivery.md)。

## 当前状态（2026-10-27）

[PR #3](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/pull/3) 已合并，
[main CI](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/actions/runs/40461209155)
的快速检查和 `ci-gate` 成功，ROS job 按设计跳过。源码白名单和人工交付工具已入库。
后续工作统一跟踪在 [Issue #4](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/issues/4)。

本轮已核验真实 Humble 镜像 digest。ROS Actions 演练、管理员门禁设置、本机 Docker、
Atlas 完整构建和双版本交付/回滚仍需实际结果；文件存在不表示这些步骤通过。
当前协作者账号只有写权限，管理员设置由仓库所有者执行。

## 1. 日常 Git 与源码边界

新任务从最新 `main` 创建 `feat/<issue>-<slug>`、`fix/<issue>-<slug>`、
`docs/<issue>-<slug>` 或 `chore/<issue>-<slug>`；提交采用 `type: imperative summary`，
正文记录原因、方案和影响。Issue #4 的分支为 `chore/4-workflow-activation`。

Agent 创建分支、提交、推送和合并前，向用户说明名称、内容和验证结果并取得审批。
合并审批同时授权 GitHub 自动删除该 PR 的远程分支；本地分支删除另行审批。
不重写已合并历史。仅暂存任务相关路径，审查 `git diff --cached` 后提交。

`.gitignore` 只开放远程 home 中 ROS 工作区的 `src/`；设备凭据、历史记录、生成输出、
实验 notebook、校准数据及嵌套 `dlib` 留在本地。迁移新代码时逐项审查白名单。
课程源码原有格式保持基线，避免顺带重排。

## 2. 本地快速检查与协作者设置

本地无需 ROS；需要 Python 3.10+、PyYAML 和 Bash。CI 另运行 ShellCheck。

```bash
python3 scripts/ci/fast_checks.py
python3 -m unittest discover -s tests -v
python3 scripts/github_setup.py --labels
python3 scripts/github_setup.py --labels --apply
```

无 `--apply` 时只展示计划，不联网写入。标签步骤只创建缺失标签，保留已有描述/颜色。
`--settings`、`--require-ci`、`--release-reviewer` 都需要管理员权限；混合请求会先检查
全部权限，避免标签写到一半才发现管理员步骤无法执行。

`fast-checks` 检查语法、结构和工作流工具测试，不执行设备实验代码。
它不提供 ROS、Atlas 或物理验收证据。PR、main push 和手动运行都触发 CI。

## 3. 先在 GitHub 演练 ROS CI

无需本机 Docker，直接向官方镜像注册表核验 digest 和 Linux amd64/arm64 清单：

```bash
python3 scripts/ci/pin_ros_image.py --check
# 需要更新锁定文件时去掉 --check，再通过 PR 审查该变化。
```

`ci/ros-base-image.txt` 固定基础镜像，APT/rosdep 包仍可能更新；保存实际包版本清单。
在审批并推送固定 digest 的分支后，演练该分支的 CI：

```bash
gh workflow run ci.yml --ref chore/4-workflow-activation -f run_ros=true
```

检查该 SHA 的 `fast-checks`、`ros-build-test`、`ci-gate` 全部成功及 ROS 日志。
ROS job 构建/测试 `dofbot_info`，展开 URDF，检查无 GUI launch 发布模型与关节状态；
不构建旧 ARM64 运动学服务，也不宣称进行物理仿真。
容器运行阶段使用显式 bridge 网络，让 `ament_xmllint` 获取 ROS schema；
`ROS_LOCALHOST_ONLY=1` 保持 DDS 只在容器内。后续再将 schema 缓存到镜像以恢复全程离线。
失败时保留完整构建/运行日志；ROS job 保存测试结果、环境包版本，保留 30 天。

演练通过、PR 审批合并、main 验证后，设置仓库变量并核对后续运行：

```bash
gh variable set ROS_CI_ENABLED --body true
```

若当前协作者不能设置变量，由所有者执行。随后验证 ROS 输入变更会选中该 job，
纯文档变化跳过；失败、取消或意外跳过选中检查均应令 `ci-gate` 失败。
只有 `ci-gate` 作为必需检查，避免文档 PR 因 ROS 跳过而卡住。

## 4. 所有者配置仓库门禁

所有者在审查过的代码版本运行；先核验当前 main 的 CI 成功。
本项目期望受保护 `main`、零强制批准人数、必需 `ci-gate`，禁止强推和删除 main，
合并后自动删除功能分支。低风险可自审；高风险仍由另一成员评审并提交 Atlas 证据。

```bash
python3 scripts/github_setup.py --settings --require-ci
python3 scripts/github_setup.py --settings --require-ci --apply
gh api repos/Xtinerpher/MechanicalArmOperatingSystem --jq '{default_branch,delete_branch_on_merge}'
gh api repos/Xtinerpher/MechanicalArmOperatingSystem/branches/main/protection
```

脚本提交的是本项目约定的保护策略；已有更严格规则时先比较，避免覆盖。
私有仓库的保护及发布审批功能取决于 GitHub 套餐；所有者应核实功能可用性。
API 拒绝时记录错误并讨论替代方案，不自动公开仓库或把人工约定称为已强制执行。
不同 API 写入不是事务；中途失败后核对已经成功的步骤，再重试未完成项。

## 5. ROS 工作流跑通后配置本机 Docker

在 Docker Desktop 为当前 WSL 发行版启用集成，回到该终端确认：

```bash
docker version
docker buildx version
bash scripts/ci/run_ros.sh
```

这让以后 ROS 修改可在推送前本地演练。固定基础镜像与 GitHub 相同；
容器成功仍不能替代 Atlas 的 ARM64、旧原生依赖和设备验收。

## 6. Atlas 的开发与正式验证两条路径

| 场景 | 工作区与命令 | 结果用途 |
| --- | --- | --- |
| 课程练习、快速调试 | 原课程目录，`setenv.sh` 与 `--symlink-install` | 开发证据 |
| PR 候选、正式演示、F1–F4 验收 | 干净候选或版本目录，`scripts/atlas/checks.sh` | 指定提交的软件证据 |
| 发布/回滚 | 版本目录，`scripts/deploy.sh` | 安装与恢复证据 |
| 真实抓放、停止、故障处理 | 从指定版本启动，现场人工监督 | 单独的物理验收证据 |

两条路径共享 Humble、依赖和接口，不要求相同目录或构建方式。
正式运行也从验收过的版本目录启动，不能验证新候选后又运行旧课程 overlay。
候选验证在新的 Conda 终端执行，不 source 旧 `setenv.sh`：

```bash
conda activate ros-arm-env
bash scripts/atlas/checks.sh /absolute/candidate/ros2_dofbot_ws
```

脚本检查 ARM64、原生依赖、完整构建/测试和无运动模型显示。
旧库需要 `liborocos-kdl.so.1.4`；缺失时获取兼容构建，不用跨 ABI 软链接绕过。
为本机模型检查保留 ROS domain 83，避免已有运行节点污染结果。
复制 [Atlas 记录模板](test-records/TEMPLATE.md)，记录完整 SHA、环境与日志；
实物放置独立于 `MotionStatus=completed`，未测项目标记原因。

## 7. 人工源码交付与回滚

软件验证后提交包含 `Commit: <完整测试SHA>`、`Software result: passed` 的记录。
记录提交可晚于测试提交，但源码及工具必须一致。main CI 成功后，经审批创建并推送
里程碑标签，如 `v0.1.0`。先在 Atlas 演练两个版本和回滚，保持发布变量关闭。

```bash
python3 scripts/delivery.py package --ref v0.1.0 \
  --evidence docs/test-records/YYYY-MM-DD-issue-commit.md
```

由所有者配置受支持的 `software-release` 审批环境与受保护分支限制：

```bash
python3 scripts/github_setup.py --release-reviewer YOUR_GITHUB_LOGIN --apply
```

核实审批规则生效且双版本演练成功后，才设置 `RELEASE_ENABLED=true`。
从 main 手动运行 Source delivery，选择标签与记录；审批后生成草稿 Release。
人工复核 manifest、校验和及证据再发布。SSH 自动部署仍留待后续设计。

从可信 Release 下载源码包和 `.sha256`，在 Atlas 使用受信任的部署工具。
先停止相关任务/服务，运行：

```bash
bash scripts/deploy.sh install --root /home/HwHiAiUser/arm-releases \
  --archive arm-v0.1.0.tar.gz --checksum arm-v0.1.0.tar.gz.sha256 --dry-run
bash scripts/deploy.sh install --root /home/HwHiAiUser/arm-releases \
  --archive arm-v0.1.0.tar.gz --checksum arm-v0.1.0.tar.gz.sha256 --confirm-idle
bash scripts/deploy.sh rollback --root /home/HwHiAiUser/arm-releases \
  --to v0.1.0 --confirm-idle
```

包校验成功不代表来源可信，应从预期 Release 下载。候选在最终版本目录构建；
失败保留原指针及日志，切换后验证失败恢复原指针，重复版本不会覆盖。
`current`/`previous` 仅切换软件选择，不改变运行中的进程，不启动真实动作。
新终端中依次激活 Conda、source Humble、source 当前版本的
`workspace/install/setup.bash`，再人工启动所需软件。

Issue/PR/日志用于观察交付时间、失败恢复、F1–F4 和安全停止；数据充分后再考虑仪表盘。
