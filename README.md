# MechanicalArmOperatingSystem

基于计算机视觉的智能机械臂垃圾分拣与管理系统。在线目标平台为 Atlas，电脑通过浏览器操作。需求与课程验收见 [需求报告](docs/需求报告.md)，架构依据见 [ADR-0001](docs/adr/0001-atlas-runtime-and-task-state.md)。

本地整合分支为 `codex/project-integration`。已接通扫描、校正像素定位、本地示教动作策略、批次协调、FastAPI、SQLite 和 Vue 页面；真实前后端已通过设备替身的软件闭环。Atlas 构建、真实相机/OM、原生 IK 和实体抓放未验证，不能据此声称课程验收完成。

运行入口见 [项目整合与运行](docs/project-integration.md)：包含 Windows/Linux 软件环境、页面构建、临时库启动、配置格式和 Atlas 无实体运动的下一层命令。本轮不推送、不修改已有库或 CI/CD、不执行设备动作。动作完成不代表实际正确投放。

- [扫描契约](docs/vision-scan-contract.md)：原图独立保存，框及标注图使用透视校正空间。
- [本地核心来源](docs/local-core-integration.md)：压缩包摘要、公式、普通 IK 和关节序列对照。
- [应用说明](remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/README.md)：模块、入口、ROS 接口与执行边界。
- [后端接口](docs/backend-api.md)、[前端协议](docs/frontend-http-adapter.md)、[前端构建](remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/README.md)。
- [离线视觉](vision/README.md)：数据、训练及独立推理资产；模型、数据和环境不入 Git。
- [整合验证记录](docs/test-records/2026-11-13-project-integration.md)：实际结果与未验证事项。
- [工作流搭建与使用](docs/workflow-setup.md)、[仓库规则](AGENTS.md)。

源码检查不连接设备：

```bash
python scripts/ci/fast_checks.py
python -m unittest discover -s tests -p test_backend.py -v
```

需要 Python 3.10+、对应测试依赖；静态 shell 检查需要 Bash。完整工作流测试依赖 Linux，软件整合的依赖及命令见运行文档。默认动作模式为 dry-run，真实模式需已核验配置与另行现场授权。
