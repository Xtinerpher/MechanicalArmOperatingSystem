# 工作流搭建与使用

本指南连接 Issue、功能分支、PR、CI、Atlas 验证和人工软件交付。
决策与风险规则见 [Git 与 DevOps](agents/git-devops.md)，
分层验证的原因见 [ADR 0003](adr/0003-layered-ci-and-manual-delivery.md)。

## 当前状态与边界

本次新增 CI、草稿发布工作流、模板、检查和安装/回滚脚本，并完成本地工具测试。
**尚未运行 GitHub Actions、固定真实镜像 digest、应用远端设置或完成 Atlas 验收。**
当前沙箱无法连接 GitHub 代理，Docker 未接入 WSL，根仓库 `.git` 不可写；
因此没有创建分支、暂存、提交或推送。请在有相应权限的终端完成下面的启用步骤。

本地不需要安装 ROS。快速检查使用 Python 3.10+、PyYAML、Bash，CI 还运行 ShellCheck。
Docker 只用于 ROS 容器演练；Atlas 的真实环境继续使用 ROS Humble 和 `ros-arm-env`。

## 1. 审查并提交源码边界

`.gitignore` 对设备 home 采用白名单：只开放 ROS 工作区的 `src/`。
`.ssh`、历史记录、设备配置、生成输出、校准数据、实验 notebook 和嵌套 `dlib`
保留在本地；后续迁移实验代码时逐项审查，不扩大为整个远程目录。
ROS 源码包含六个课程 STL（合计约 63 MB）和 ARM64 原生库；发布前确认课程资产的使用范围。

```bash
git status --short --branch
git branch --list master main
# 如果只有 master：保留原提交，仅调整本地分支名称。
git branch -m master main
# 替换示例编号为对应 GitHub Issue；从当前文档基线分出工作流分支。
workflow_issue=123
git switch -c "chore/${workflow_issue}-workflow-bootstrap"
git add .gitignore .dockerignore .github Dockerfile.ci ci scripts tests \
  remote-robotic-arm/RobotArm/ros2_dofbot_ws/src \
  docs/agents/git-devops.md docs/agents/workflow.md docs/workflow-setup.md \
  docs/adr/0003-layered-ci-and-manual-delivery.md docs/test-records/TEMPLATE.md README.md
git diff --cached --stat
git diff --cached --check -- . ':!remote-robotic-arm/RobotArm/ros2_dofbot_ws/src'
```

审查后按贡献规范提交并推送该功能分支，创建到 `main` 的 PR。
不要用 `git add .`；现有未跟踪文档可能属于其他工作。
首次导入课程源码有既存行尾空格，上面的空白检查仅排除该基线；后续源码变更恢复完整 diff 检查，勿顺带重排课程代码。
首次纳管会把课程源文件完整加入 Git；本次对它们的修改仅涉及构建依赖、
动态库安装和安装目录中的 URDF 查找，不改变运动学公式。

## 2. 运行并启用快速 CI

```bash
python3 scripts/ci/fast_checks.py
python3 -m unittest discover -s tests -v
# 默认仅显示计划；--apply 才写入 GitHub。
python3 scripts/github_setup.py
python3 scripts/github_setup.py --apply
```

若本地缺少 PyYAML/ShellCheck，使用操作系统包管理器安装 `python3-yaml shellcheck`。
`fast-checks` 检查 Python 语法、XML/URDF、JSON/YAML、Markdown 围栏、Shell 语法和工具测试；
不执行实验脚本、不导入驱动。动作引用固定到 commit。后续应用行为测试放在 `tests/` 下可发现的测试包中。

PR、合并到 `main` 和手动运行都会触发 CI。只有 `ci-gate` 需要设为必需检查；
它要求快速检查成功，选中的 ROS 检查也必须成功，取消、失败或意外跳过都会阻断。
首次合并及 `main` CI 成功后再运行：

```bash
python3 scripts/github_setup.py --apply --require-ci
```

脚本配置 `main`、合并后删分支、八个标签及分支保护。低风险保留自审；
高风险另一个成员评审及 Atlas 记录由团队检查，模板勾选本身不能强制执行这些要求。
GitHub 套餐/仓库可见性可能限制保护功能；API 拒绝时保留错误并解决权限，不绕过门禁。

## 3. 演练并启用分层 ROS CI

在 Docker 可用且能访问镜像仓库的终端：

```bash
python3 scripts/ci/pin_ros_image.py
bash scripts/ci/run_ros.sh
```

将真实 digest 的变化通过 PR 提交；从 Actions 手动运行 CI 并勾选 `run_ros`。
演练成功后启用持续检查：

```bash
gh variable set ROS_CI_ENABLED --body true
```

`ros-build-test` 使用固定基础镜像，构建/测试 `dofbot_info`，展开 URDF 并确认
无 GUI launch 发布模型与关节状态。ROS 输入、Dockerfile 和检查脚本的变化触发它，
纯文档变化跳过。尚未启用时摘要明确仅提供快速检查证据，不宣称 ROS 通过。
失败保留完整构建和运行日志；所有 ROS 运行保存测试结果及包版本，保留 30 天。

本阶段不构建 ARM64 的 `dofbot_server`。旧库 ABI 是独立阻塞项；
Humble 容器成功不代表 Atlas 链接成功、运动学正确或物理投放成功。

## 4. Atlas 软件验证与人工验收

先提交源码并在 Atlas 准备独立的干净候选工作区，不覆盖课程工作区。
在已经配置旧版原生依赖的终端运行：

```bash
conda activate ros-arm-env
bash scripts/atlas/checks.sh /absolute/candidate/ros2_dofbot_ws
```

该脚本检查 ARM64、Humble、动态库依赖，执行完整 `colcon` 构建/测试及无运动模型检查。
缺少 `liborocos-kdl.so.1.4` 时会失败；获取兼容构建，不创建跨 ABI 的软链接。
它不启动运动学服务或舵机节点。旧代码已有 lint 问题时按实际失败记录，不伪造全通过。
模型检查使用仅本机可见的 ROS domain 83；为此项目的验证保留该 domain，避免已有运行节点污染证据。

复制 [记录模板](test-records/TEMPLATE.md)，记录完整测试 SHA、环境、结果和日志。
软件结果与 F1–F4、模拟、实物放置、停止/故障处理分开记录。
需要运动时由人确认设备状态并现场监督，高风险合并前取得独立评审与实体验收证据。

## 5. 人工源码交付与回滚

Atlas 软件检查通过后提交记录，记录以 `Commit: <完整测试SHA>` 和
`Software result: passed` 标识；记录提交可以晚于测试，但源码及工具必须保持一致。
完成该提交的 `main` CI，再创建并推送里程碑标签，例如 `v0.1.0`。

准备一个有权限的发布审批人：

```bash
python3 scripts/github_setup.py --apply --require-ci --release-reviewer YOUR_GITHUB_LOGIN
```

在 GitHub 验证 `software-release` 的审批与受保护分支限制已生效。
在 Atlas 先用本地生成的两个不同版本源码包，人工执行安装与回滚演练；包生成命令：

```bash
python3 scripts/delivery.py package --ref v0.1.0 \
  --evidence docs/test-records/YYYY-MM-DD-issue-commit.md
```

成功演练后才执行 `gh variable set RELEASE_ENABLED --body true`。
从 `main` 手动触发 **Source delivery**，选择标签与记录；审批后生成草稿 Release。
检查 manifest、校验和、记录和内容后由人发布。当前没有 SSH 密钥或自动部署到 Atlas。

从可信 Release 下载源码包和 `.sha256`，在 Atlas 保留受信任的本仓库部署工具。
先停止相关任务与服务，再执行（示例部署根目录请按机器实际路径调整）：

```bash
bash scripts/deploy.sh install --root /home/HwHiAiUser/arm-releases \
  --archive arm-v0.1.0.tar.gz --checksum arm-v0.1.0.tar.gz.sha256 --dry-run
bash scripts/deploy.sh install --root /home/HwHiAiUser/arm-releases \
  --archive arm-v0.1.0.tar.gz --checksum arm-v0.1.0.tar.gz.sha256 --confirm-idle
bash scripts/deploy.sh rollback --root /home/HwHiAiUser/arm-releases \
  --to v0.1.0 --confirm-idle
```

`--dry-run` 只验证包，不创建部署目录；SHA-256 检测损坏，可信下载来源保证身份。
新版本在最终 `releases/<version>/` 中构建，避免移动 ROS overlay 和 symlink-install。
`current`/`previous` 仅切换软件选择，**不会切换已运行进程**。
切换后检查失败会恢复指针；失败候选及 `logs/` 保留以便调查，重复版本不会覆盖。
回滚只接受验证成功的旧版本；两版成功安装后才能实际演练回滚。

人工重启软件时，在新终端先激活 Conda、source Humble，再 source
`<root>/current/workspace/install/setup.bash`；不要 source 旧的绝对路径 `setenv.sh`。
部署成功后仍需独立人工验收，脚本不启动真实动作。

## 6. 日常闭环与后续升级

Issue 明确预期与验收 → 短期功能分支 → 小而连贯的提交 → PR 风险与证据 →
CI → 对应 Atlas/人工门禁 → 合并 → 需要时交付 → 观察问题并回填 Issue。
用 Issue/PR/测试记录观察交付时间、CI 通过率、失败与恢复、分拣结果和安全停止。
部署前不虚构部署频率，不额外搭建仪表盘。

SSH CD、`atlas-software` 审批、进程切换和 `systemd` 是下一阶段的单独设计与审查项。
在网络、ABI 和人工交付演练稳定前，保持手动交付路径。
