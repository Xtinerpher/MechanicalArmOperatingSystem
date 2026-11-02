# Issue #8：停止调度与模型 smoke 修复记录

本记录形成时：**工作树修复已验证，提交、推送和新 Atlas 候选尚待审批**。
起点：`b56f010ee3294eb8eea967ca5fcb76d7b7f3a073`，
分支 `feat/8-vision-scan-calibrated-localization`。
此前[精确候选失败记录](2026-11-02-8-4b537114-atlas.md)继续有效，不能据此改写为通过。

## 停止请求未唤醒 executor

在原 `4b537114…-retry-dynamic` 候选上重新运行原失败测试，复现主体失败和 teardown
错误；进程保留线程，诊断程序在 55 秒时终止了该诊断进程组。
随后将场景缩为真实 ROS Scan：30 秒替身延迟、客户端超时、调用 stop，并等待一秒。

| 单变量试验 | 一秒内完成回调 | pending delays | stop Future |
| --- | --- | --- | --- |
| 原代码 | 否 | 1 | 未完成 |
| 仅绑定 delay Future | 否 | 1 | 未完成 |
| 仅在 stop 后 wake | 是，约 2.19 ms | 0 | 已完成 |
| 绑定 Future 并 wake | 是，约 2.65 ms | 0 | 已完成 |

失败变体在额外 rescue wake 后均正常退出。直接原因是外部线程完成延迟 Future 后，
等待中的 executor 未被唤醒，协程不能继续排空请求。

经用户批准，只移植 #7 提交 `382113c65a4107ed046729f665114b932fabb3e2`
的三处共享替身改动：绑定 delay Future、在 stop 时创建绑定 executor 的停止 Future、
在锁外唤醒 executor。没有复制 #7 的运动节点或其契约转换改动。
测试保持一秒判定，并增加 Future 无异常完成和重复停止检查；失败时仍执行线程清理。

增强测试在 Atlas 原代码上失败，清理后 2.57 秒正常退出；
将精确修复源码仅载入诊断进程内存后，全部 12 项 ROS 运行时测试通过，约 2.63 秒。
这不是新精确候选的完整验收；原候选源码没有被替换。
本地 x86 Humble 的原停止测试也可能通过，因此不能以本地通过排除 Atlas 调度问题。

## 模型发布通过不能掩盖异常退出

新增 CLI 回归使用外部 ROS 替身和真实 OS 子进程：子进程报告 `-6` 而 launcher 返回 0
时，原脚本仍打印 PASS 并返回 0，测试明确失败。修复将 PASS 移至清理完成之后，
检查 launcher、子进程退出日志、关闭超时和遗留进程组；强制终止必须判为失败。
仅接受请求关闭之后的 SIGINT（-2），其他非零退出及提前 SIGINT 均失败，保留完整日志。
子进程判定依赖 Humble launch 的 `process has died [pid …, exit code …,` 日志格式。

SIGINT 只发给 launcher，由其转发给子进程。Atlas A/B 中原进程组方式让 C++ 节点
记录两次 SIGINT，历史候选曾因此出现 context invalid 和 -6；重复信号与该次 -6
之间尚无确定性复现证明，不能把历史异常全部归于同一原因。
只发 launcher 后 C++ 节点正常退出，但 Python joint_state_publisher 连续三次退出码 1。
其入口在 SIGINT 已关闭 context 后无条件调用 `rclpy.shutdown()`，报
`rcl_shutdown already called on the given context`。launcher 仍返回 0。
新 smoke 在同一环境正确返回 1，没有打印 PASS。

## 私有依赖方案，尚未上传

Atlas 当前全局包为：

- JSP `2.3.0-1jammy.20230624.102915`，arm64。
- rclpy `3.3.8-2jammy.20230426.073431`，arm64；已只读核实提供 `try_shutdown()`。

用户同意准备候选私有 JSP 覆盖。已取得以下包，只在本地解包检查：

| 项目 | 值 |
| --- | --- |
| 包 | `ros-humble-joint-state-publisher` |
| 版本/架构 | `2.4.0-1jammy.20260908.003101` / arm64 |
| 大小 | 16090 bytes |
| SHA-256 | `b79f2c2ac8ce8473f88bd67cd39ebc73ccbdb3a30eea492da5941906b19fb56e` |
| JSP Python 源码摘要 | `21df681d39ba2ed0fa9eca843ee742f61f769112d2840c5b2ccd009a57bf784a` |

来源为清华 ROS2 Ubuntu 镜像的 jammy/arm64 包索引。已使用测试容器的 ROS 公钥验证
InRelease 的 Open Robotics 签名（指纹 `C1CF6E31E6BADE8868B172B4F42ED6FBAB17C654`），
再核对压缩索引 SHA-256/大小和索引内该 deb 的 SHA-256/大小。
官方 packages.ros.org HTTPS 证书域名校验失败，未关闭 TLS 校验。
[上游 2.4.0](https://github.com/ros/joint_state_publisher/tree/2.4.0)
提交为 `bbcac1ebfc43f920ed0b5e17d75cdc674c4229e6`，包含 “Gracefully handle SIGINT”。

建议在获准的新候选内用 `dpkg-deb --extract` 解包，前置其 `opt/ros/humble` 到
`AMENT_PREFIX_PATH`，前置该包的 Python site-packages 到 `PYTHONPATH`。
验证实际选中的 executable、模块、distribution 版本与摘要，再运行同一严格 smoke。
不运行全局 apt/dpkg 安装，不覆盖 #7 或既有候选。审批前尚未证明该覆盖在 Atlas 通过。
2.4.0 同时调整 URDF 解析，因此必须重测模型发布，不能仅看退出函数变化。

## 本地验证

隔离容器基于已有 `arm-ros-ci` 镜像 `528dcec7129d`，工作区另建干净目录；
镜像中残留的 #7 测试没有作为 #8 的输入。容器 apt 下载因 Docker 代理解析失败，
改用隔离路径中的 NumPy 1.24.4、opencv-python-headless 4.10.0.84 Python 3.10 wheels，
未改宿主或 Atlas 的依赖。该环境与 Atlas 的 NumPy/OpenCV 版本不同。

- 两包构建通过；应用 pytest 49 通过；colcon 汇总 53 tests、零 errors/failures/skipped。
- 替身 ROS Service/Action smoke 通过。
- 真实 headless 模型 launch 的新严格 smoke 通过，两个子进程均 cleanly finished。
  容器使用 JSP 2.4.0 和 rclpy 3.3.22，不能据此声称 Atlas 旧 rclpy 的组合已经通过。
- CLI 回归覆盖异常子进程、正常关闭、关闭后的 SIGINT、提前 SIGINT、关闭异常与强制终止。

这些是未提交工作树与进程内诊断的证据。新提交仍须 GitHub CI 和精确 Atlas 候选检查。

## 常驻模型固定图基线

在旧精确候选的实际适配器上使用一张已存固定图、相同 OM 和 synthetic 配置；
模型常驻，预热五次，各测二十次。只在远程临时目录保存扫描输出并在结束时清理。
没有打开相机。SDK、适配器的全部重复输出一致，SDK 资源清理后进程正常退出。

| 范围 | 中位数 | P95（nearest rank，20 次） | 最大值 |
| --- | --- | --- | --- |
| 已加载 SDK infer，预先量化输入 | 18.23 ms | 18.27 ms | 18.30 ms |
| 应用适配器调用，含验证与类型转换 | 146.72 ms | 149.50 ms | 150.89 ms |
| 完整固定图 Scan，含 PNG/记录 | 308.73 ms | 312.38 ms | 403.95 ms |

首次适配器调用约 34581 ms，包含 SDK 导入和模型加载，不包含此前构造函数读取模型摘要。
Scan 的 capture 使用内存图片副本，不含真实相机开关或曝光延迟，也不含 ROS 服务往返。
二十次固定图测量不是正式 F1 的光照分组/百帧验收。当前不调整加载或性能策略；
后续启动就绪判定、客户端超时和是否预热应依据这些不同范围的耗时讨论。

## 证据与后续

脚本、原始输出、包/签名索引、固定图计时及摘要位于 Git 忽略目录
`artifacts/atlas/2026-11-02-8/repairs/`。诊断源码只保留在该目录，不进入产品。
原诊断日志中的 password 提示不包含密码；不得将凭据写入证据或提交。

计划按共享停止修复、smoke 判定、验收文档拆成三个提交，审批后推送现有 #8 分支。
新候选须核对源码、验证附件和依赖摘要，重跑构建、测试、两个 smoke 与十二项 OM 固定图。
[现场方案](2026-11-02-8-field-plan.md)另待测量与批准；#7 人工验证、真实取像、毫米误差
及 G2 实抓仍未完成。#8 与 PR #23 保持打开/草稿，不进行合并或关闭。
