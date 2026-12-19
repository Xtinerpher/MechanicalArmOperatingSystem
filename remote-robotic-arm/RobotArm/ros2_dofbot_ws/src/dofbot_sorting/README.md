# 分拣应用

本包包含扫描、平面定位、本地关节动作策略、完整批次协调、存储和网页。正式接口归 `dofbot_info`，数学服务归 `dofbot_moveit`。在线运行集中 Atlas；网页不能直接控制舵机。运行命令与配置见 [项目整合与运行](../../../../../docs/project-integration.md) 和 [工作台现场试用](../../../../../docs/workbench-atlas.md)。

## 运行边界

- `sorting_software`：真实 FastAPI、Vue、临时 SQLite 和协调器，像素、预测、IK 与回读为替身；不依赖 ROS，不导入 Arm_Lib。
- `sorting_coordinator`：唯一 Store 写入进程，使用真实 ROS Scan/Motion 与无运动探针；同库第二进程被写锁拒绝。
- `sorting_vision`：独占相机，先透视校正后推理，保存原图、校正标注图和 scan.json；不调舵机。
- `sorting_motion --config ... --mode dry-run`：默认只记录并回显关节；真实模式要求显式 real 与 measured/verified 配置。
- `sorting_backend serve`：单 worker，数据库只读，控制经 ROS 转发；稳定签名环境变量、同源地址和静态目录见 [后端说明](../../../../../docs/backend-api.md)。
- `sorting_backend coordinator`：只提供未就绪的控制/存储端点，不执行完整批次；不与完整协调器同时启动。

## 处理过程

勾选与语音只指定目标集合，每色一件；每轮在当前有效扫描中按基座 Y 从小到大选取可定位目标，同 Y 优先高置信度。抓后仍可靠检出就重新定位、重新排序，不轮换。非目标色不影响完成。全批抓取预算为 max(3, 2 × 目标色数)，先复核最后一次再判上限。动作正常结束后连续两次新扫描均无该色候选才判成功；低分候选会打断连续计数，已成功颜色可靠重现则重新纳入目标。始终未抓过的缺失色不能算成功。连续 3 次未可靠检出待抓目标、次数用尽仍未完成、同色多个可靠候选、无法安全定位或设备异常进入人工核对。超时、执行失败、动作未知不重发。

本地普通 IK 每次抓取仅求解一次，tar_z=0 表示平面求解模式，公共 pick_mm.z 保留基座物理高度。已到观察位时直接使用有效回读，否则按两步归位。抓放沿用十一步联合六舵机指令，每步核对姿态。示教参数历史快照在 `config/local-source.json`，不能直接用于现场运行。

导入纯模块不连接设备。真实驱动只在显式运动入口加载，真实命令会移动机械臂；dry-run 回显不是物理仿真。当前未执行实体动作。`MotionStatus.completed` 只表示序列结束，v2 目标成功以两次视觉复核为准，投放是否正确由现场核验。

## ROS 接口

以下除数学服务外均在 `/sorting` 下：

| 名称 | 类型 | 职责 |
| --- | --- | --- |
| scan | Scan | 扫描候选、空间、模型和文件引用 |
| motion | Motion Action | observe/sort、反馈和终态 |
| vision_ready / motion_ready | std_srvs/Trigger | 实际取流推理或关节回读，以及配置摘要和模式 |
| motion_stop | std_srvs/Trigger | 关闭后续动作准入，不中断当前路径，不是急停 |
| batch_control / batch_status | BatchControl / BatchStatus | 批次控制及状态 |
| control_session / session_heartbeat | ControlSession / SessionHeartbeat | 页面身份、控制权及真实心跳 |
| control_request_status / control_request_resolve | ControlRequestStatus / ControlRequestResolve | 原请求查询与收敛 |
| runtime_readiness | RuntimeReadiness | 五项就绪证据 |
| /kinematics | Kinemarics | 本地 trial_service 显式 remap；米输入、舵机度输出 |

生成接口全部重建，不能混用旧版本。ROS pick_mm 使用最多一个 PointMm 的序列：observe 为 []，sort 为单个基座毫米点。桶标识固定 harmful/kitchen/recyclable/other。扫描状态固定四态，空候选不是批次完成。框为校正图整数半开区间，原图与标注图分别保留空间，详见 [扫描契约](../../../../../docs/vision-scan-contract.md)。

## 无运动检查

已构建并加载 Humble 环境时：

```bash
ros2 run dofbot_sorting sorting_smoke
```

独立契约替身用于消息往返，不包含持久化闭环，也不能代替真实设备：

```bash
ros2 run dofbot_sorting sorting_substitute
```

不要在正式节点同一命名空间同时启动替身。Action 取消被拒绝，客户端超时不重发；unknown 后检查并重启，不自动清除门禁。

源码 Python 回归与真实网页软件闭环见 [运行文档](../../../../../docs/project-integration.md)，OM 与相机说明见 [VISION.md](VISION.md)，前端构建见 [web/README.md](web/README.md)。本轮软件证据不替代 Humble/Atlas 构建、模型输出比较和现场分拣。
