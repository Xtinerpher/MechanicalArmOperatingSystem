---
status: accepted
---

# 分层 ROS CI 与人工软件交付

日期：2026-10-26。用户确认先采用分层验证，保持完整运动学构建与实体验收在 Atlas。

## 原因与取舍

课程 `libdofbot_kinemarics.so` 是 ARM64 二进制，依赖
`liborocos-kdl.so.1.4`，RUNPATH 含 `/opt/ros/melodic/lib`。更换 Runner
架构并不能解决旧 ABI 与 Humble 的兼容问题；不能用新版本库的同名软链接伪造兼容。
原生库源码不在当前目录中，暂不重写课程运动学算法。

GitHub 的 x86 Humble 容器构建 `dofbot_info`，检查 URDF 及无 GUI 的模型显示。
它只注册模型资源，不构建或启动 `dofbot_server`，也不运行真实动作。
这让接口与模型改动可以较早获得反馈，代价是不能在 GitHub 证明完整工程可链接、
运动学结果正确或实物投放成功。模型显示也不等同于物理仿真。

Atlas 在已有依赖环境中执行完整构建、包测试、动态依赖检查和无运动模型检查。
缺少旧版 ABI 时必须失败；后续单独获取兼容库或评估从源码重建。
安装目录替代硬编码 URDF 路径，课程动态库显式链接并安装，便于版本隔离；
这两项更改不调整运动学公式，仍需要 Atlas 验证。

首版 CD 生成带校验和的源码包及草稿 Release，人工下载、停止任务并运行安装脚本。
新版本在最终目录构建，成功后切换软件指针，失败保留日志与原版本；
切换后检查失败则恢复原指针。脚本不管理正在运行的进程，也不启动动作。
SSH 自动部署和 `systemd` 留待人工双版本安装、回滚验收之后。

## 启用条件

基础镜像必须解析为真实 digest；ROS 工作流演练成功后设置 `ROS_CI_ENABLED=true`。
镜像 digest 固定基础层，APT/rosdep 仍可能随上游更新，因此保留实际包版本清单，
本版不宣称依赖能够逐字节重现。

ROS 容器在 `colcon test` 期间使用显式 bridge 网络，因为 `ament_xmllint` 需要取得
ROS package schema；`ROS_LOCALHOST_ONLY=1` 仍隔离容器内 DDS。后续可把 schema
缓存到镜像并恢复全程离线运行，作为 CI 加固项。

发布需要通过 CI、Atlas 软件记录、受保护 Environment 审批和人工 Release 复核。
分支保护只在 `ci-gate` 首次成功后启用；高风险的独立评审和实体验收由团队审核落实。
初次实施时（2026-10-26）的环境无法连接 GitHub、运行 Docker 或写入根仓库 `.git`。
2026-10-27 已合并初始 PR 并通过快速 CI；最新阶段与验证证据见
[搭建指南](../workflow-setup.md)，远端配置和 Atlas 验收仍分别核实。
