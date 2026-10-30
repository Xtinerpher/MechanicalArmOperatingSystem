# 工作流搭建与使用

本指南连接 Issue、功能分支、PR、CI、Atlas 验证和人工交付。
决策见 [Git 与 DevOps](agents/git-devops.md)；旧原生库的边界见
[ADR 0003](adr/0003-layered-ci-and-manual-delivery.md)。

## 当前状态（2026-10-30）

[PR #5](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/pull/5) 已 squash 合并。
ROS Actions 演练在提交 `42cd37b` 上通过，
[合并后的 main CI](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/actions/runs/40512142218)
在提交 `968f6f8` 上通过，`fast-checks`、`ros-build-test` 和 `ci-gate` 均成功。
仓库变量 `ROS_CI_ENABLED=true` 已设置，后续相关 ROS 变更会自动选择 ROS job。
实时进度和证据统一跟踪在 [Issue #4](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/issues/4)。

[PR #19](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/pull/19) 已修复
Atlas 离线 XML schema 解析；[PR #20](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/pull/20)
已合并课程包格式修复和 Atlas 验证记录。最新 `main` 提交
`2149bcc014a0e954cbe68c5b486280b027061446` 的
[CI run 41043856120](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/actions/runs/41043856120)
中，`fast-checks`、`ros-build-test` 和 `ci-gate` 全部通过。

| 工作 | 已有证据与剩余范围 |
| --- | --- |
| 镜像与本地 Docker | Humble digest 核验、GitHub 演练和本地 Docker ROS 检查已通过 |
| 设置工具 | 协作者标签与管理员设置已分离，权限预检及保留已有标签的行为已有测试；远端标签尚未补齐 |
| GitHub 应用检查 | 已构建测试 `dofbot_info` 和 `dofbot_sorting`，通过替身 Service/Action 启停与无运动模型检查；不构建课程 ARM64 可执行文件 |
| Atlas 课程包 | 干净候选 `ee64f0c5c1345b3666f2a12f77a44545ac57b073` 的 `dofbot_info`、`dofbot_moveit` 构建、包测试、依赖解析和模型检查通过，脚本退出码为 `0` |
| Atlas cppcheck | 原始报告为 `18 tests, 0 errors, 0 failures, 2 skipped`；两项因 cppcheck 2.7 性能保护跳过，后续指定 C++ 模式的独立 Atlas 补测返回 `No problems found`、退出码 `0` |
| Atlas 应用 | `dofbot_sorting` 在 Atlas 的构建、测试和无运动通信尚待执行；推理、批次与 Web 完整链路和实机验收未完成 |
| 路径选择 | 后续 ROS 变更已实际触发 ROS job；纯文档 PR #21 的 run `41046002562` 已跳过 ROS job，且 `fast-checks` 与 `ci-gate` 均成功 |
| 仓库门禁 | 默认分支为 `main`；自动删除远端分支设置仍为 `false`；分支保护 API 返回 404，当前账号无管理员权限，保护是否生效仍需所有者核实 |
| 发布与回滚 | 双版本安装、回滚和发布审批尚未演练，按第七节安排在首个演示之后 |

Atlas 环境、完整受测 SHA、归档摘要及限制见
[课程包验证记录](test-records/2026-10-30-4-ee64f0c.md)。cppcheck 补测依据为操作者提供的
终端输出，补测文件仍在 Atlas，尚未下载；原始聚合报告未被改写。该记录保持
`Software result: partial`，不作为完整应用或发布就绪的证据。原生依赖能解析不证明
运动学 ABI 或数值正确，尚未执行求解请求。

2026-10-30 已补充纯文档 PR 所需的 `risk:low`；远端仍缺
`needs-triage`、`needs-info` 和 `ready-for-human`。
PR #19、#20 的远端分支已在各次合并批准后显式删除；这不代表仓库自动删除设置已启用。
管理员门禁由所有者执行，Issue #4 保持打开，直到剩余事项有证据或明确转交关联后续 Issue。

首版方案已确定新增 `dofbot_sorting`、FastAPI 和 Vue 3。Issue #6 已建立接口包、
无运动应用替身及两包 Docker 构建入口；视觉、批次、FastAPI、前端构建与静态产物校验
仍未实现。下文现有命令不代表后续能力已就绪；
待实施范围见[第八节](#8-首版应用的工作流增量待实施)。

## 1. 日常 Git 与源码边界

新任务从最新 `main` 创建 `feat/<issue>-<slug>`、`fix/<issue>-<slug>`、
`docs/<issue>-<slug>` 或 `chore/<issue>-<slug>`；提交采用 `type: imperative summary`，
正文记录原因、方案和影响。已合并的 Issue #4 工作分支为
`chore/4-workflow-activation`；新任务应从最新 `main` 创建分支。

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
在审批并推送固定 digest 的审查分支后，演练该分支的 CI：

```bash
gh workflow run ci.yml --ref <reviewed-ref> -f run_ros=true
```

本轮已完成的演练记录为 Run `40509736711`（提交 `42cd37b`）。

检查该 SHA 的 `fast-checks`、`ros-build-test`、`ci-gate` 全部成功及 ROS 日志。
ROS job 构建/测试 `dofbot_info` 与 `dofbot_sorting`，验证生成接口及替身 ROS 通信、
安装后的无运动启动/退出，再展开 URDF，检查无 GUI launch 发布模型与关节状态；
不构建旧 ARM64 运动学服务，也不宣称进行物理仿真。
ROS schema 已固定版本及校验和缓存到镜像，XML catalog 解析原 schema URL；
运行阶段使用 `--network none`，`ROS_LOCALHOST_ONLY=1` 保持 DDS 只在容器内。
镜像构建仍需联网获取依赖，脚本传递调用方的 HTTP/HTTPS/NO_PROXY 标准构建参数；
具体代理地址不写入源码或镜像。
失败时保留完整构建/运行日志；ROS job 保存测试结果、环境包版本，保留 30 天。

演练通过、PR 审批合并、main 验证后，由仓库所有者设置仓库变量并核对后续运行。
本项目当前已完成此步骤，变量值应保持为 `true`：

```bash
gh variable set ROS_CI_ENABLED --body true
```

若当前协作者不能设置变量，由所有者执行。随后验证 ROS 输入变更会选中该 job，
纯文档变化跳过；失败、取消或意外跳过选中检查均应令 `ci-gate` 失败。
只有 `ci-gate` 作为必需检查，避免文档 PR 因 ROS 跳过而卡住。
PR #20 及合并后的 `main` CI 已证明 ROS 输入变更会选中该 job；
纯文档 [PR #21](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/pull/21) 的
[run 41046002562](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/actions/runs/41046002562)
已跳过 `ros-build-test`，且 `fast-checks`、`ci-gate` 成功。该 run 的功能分支提交为
`e368c6babdd9f7eac22c3098982a332d63200b34`，实际 checkout 为 PR 合并测试提交
`edf24895c7c972a1bc07da1c279ea75307c43985`；这项结果验证路径选择，不增加 ROS 或 Atlas 验收范围。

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

本机验证已完成：Docker Desktop 4.89.0、Docker Engine 29.7.2、Buildx 0.36.1，
`bash scripts/ci/run_ros.sh` 返回码为 0。输出中的
`joint_state_publisher` `exit code -2` 来自测试完成后的预期 SIGINT 清理，
不表示 URDF 或模型检查失败；同时应看到 `PASS: URDF expands`。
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

当前脚本检查 ARM64、原生依赖、课程包及其依赖的构建/测试和无运动模型显示。
它只选择 `dofbot_moveit` 及其依赖，未包含平级的 `dofbot_sorting`；
应用包的 Atlas 构建、测试和替身通信需要补充验证，脚本扩展要求见第八节。
课程包验证已通过，具体结果见顶部记录；这不表示首版应用或 F1–F4 已验收。
旧库需要 `liborocos-kdl.so.1.4`；缺失时获取兼容构建，不用跨 ABI 软链接绕过。
为本机模型检查保留 ROS domain 83，避免已有运行节点污染结果。
复制 [Atlas 记录模板](test-records/TEMPLATE.md)，记录完整 SHA、环境与日志；
实物放置独立于 `MotionStatus=completed`，未测项目标记原因。

## 7. 人工源码交付与回滚

本节描述当前源码交付工具。正式打包、Release、安装切换与双版本回滚属于首板之后的
交付里程碑，不是最小完整演示的前置条件。现有 `delivery.py package` 只读取 Git 源码，
不会携带 CI 的 Vue `dist/`；应用落地后必须先完成第八节的发布扩展，才能用于完整 Web 交付。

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

## 8. 首版应用的工作流增量（待实施）

以下是 2026-10-28 确认的实施要求，不是当前脚本已经支持的命令或通过记录。
需求及验收依据见[概要设计](概要设计.md)与[最小完整演示 Spec](specs/最小完整演示.md)。

| 工作 | 当前状态 | 后续实施与验收 |
| --- | --- | --- |
| 接口与应用 | Issue #6 已建立 `dofbot_info` 新接口、`dofbot_sorting` Python 应用替身及两包构建测试 | 后续视觉、批次和 Web 继续在此边界扩展；Docker 以替身替代真实运动学及设备 |
| 原生依赖 | `dofbot_moveit` 仅在 ARM64 完整构建，Docker 只注册模型资源 | 保留边界；应用不链接课程库，真实启动需要课程运动学服务；Atlas 检查显式覆盖应用与课程两个顶层包及依赖 |
| 视觉 | 未接入正式推理应用 | CI 测前后处理、坐标和候选解析；权重/`.om` 不进入普通 CI，Atlas 单独测真实推理、输出一致性和耗时 |
| Web 运行 | 尚无 FastAPI 工程 | 单 Uvicorn worker，进程内 rclpy 客户端与独立 executor 线程；测试请求超时、服务不可用及退出清理，协调节点持有真实浏览器心跳超时判断 |
| Vue 构建 | 尚无前端工程或 lockfile | `dofbot_sorting/web/` 使用 Vue 3、Node 22 LTS 和 `npm ci`；固定具体 Node/npm 版本，Docker 和 GitHub 使用相同输入；安装静态资源至应用 share 目录 |
| CI 选择与汇总 | 当前 ROS 输入路径选择与 `ci-gate` 已启用 | 纳入应用、前端/lockfile、依赖及新增构建工具；所选检查失败、取消或意外跳过必须阻断，保存前端测试与构建日志及产物 |
| Atlas 候选 | 现有脚本只测课程包及无运动模型 | 保留旧检查，增加应用包、来源清单、FastAPI 页面/静态资源/API 与替身 ROS 检查；软件检查不得加载真实执行器或触发动作 |

G1 固定 Atlas Python 解释器路径/版本、Conda、rclpy、生成接口和推理运行时的兼容组合；
先验证实际导入与调用，不能仅凭环境名 `ros-arm-env` 推断兼容。G1 建立应用检查入口，
G2 加入定位/动作约束测试，G3 加入批次行为与 ROS 集成，G4 完成 Web 构建和候选交付。
具体应用依赖据此声明，CI 不因模块导入而强制加载 Atlas 设备库。

### 首板候选组装

1. 选取指定源码完整 SHA 的成功 CI；来源清单记录实际 checkout SHA、CI run、
   前端产物 SHA-256/文件清单、Node/npm 版本及 lockfile 摘要。PR head 和 CI 合并提交可能不同。
2. 人工取得这个提交的干净源码快照和对应前端产物，核对可信 CI 来源与摘要后，
   将 `dist/` 放入应用约定目录。候选检查须强制验证，不能只在说明中建议检查；
   产物缺失、篡改或源码不匹配均拒绝通过。Atlas 不安装 Node 或重建前端。
3. 在最终候选目录完成应用及课程包构建测试、静态资源安装与无运动冒烟，
   留存候选路径、来源清单、命令、环境、结果及日志。检查产物的页面和关联资源，不能只检查 API 健康状态。
4. 从同一受测候选启动现场演示，另记录模型、标定和配置版本/摘要及实物证据。
   候选、产物或配置变化后重验受影响部分，不回到旧课程 overlay 运行。

前端生成目录不提交 Git。CI artifact 默认保留约 30 天；验收需要长期复核时，
人工归档实际受测产物、清单及日志，不能依赖过期后的临时下载链接。

### 首板后的发布扩展

扩展 `delivery.py package` 及 Release 工作流，使归档接受并携带受测 CI 前端产物，
manifest 记录源码/受测提交、前端实际构建提交及 CI run、摘要、Node/npm 和 lockfile 信息。
修改归档内容白名单和验证规则，测试产物缺失、篡改、版本不匹配及安装后的静态资源检查；
不通过在 Atlas 安装 Node 回避这一要求。

若标签提交仅晚于软件测试提交一个证据记录提交，必须证明所有可交付输入未变，
包括应用、前端源码、锁文件、构建/依赖声明与校验工具，并携带原受测前端产物。
不得重新构建一个未经验收的 `dist/` 替换它。完成此扩展及双版本演练后再按第七节启用发布；
Release 审批、人工复核和回滚规则仍适用。
