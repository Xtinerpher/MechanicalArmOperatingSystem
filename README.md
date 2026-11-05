# MechanicalArmOperatingSystem
基于计算机视觉的智能机械臂垃圾分拣与管理系统

项目面向 Atlas 上的视觉识别、机械臂分拣与任务记录；需求与验收见
[需求报告](docs/需求报告.md)，当前设计见 [概要设计](docs/概要设计.md)。

浅色 Vue 工作台见 [前端运行说明](remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/README.md)，包含识别画面、批次控制、设备详情和历史查询。当前可运行独立演示；真实 HTTP 路径与服务端聚合仍待对接，默认入口禁止控制。接口来源与冲突见 [接口核对](docs/frontend-interface-review.md)，用户故事覆盖见 [覆盖清单](docs/frontend-user-story-coverage.md)，接入方案见 [HTTP 接入说明](docs/frontend-http-adapter.md)。

先运行不依赖设备的工作流检查：

```bash
python3 scripts/ci/fast_checks.py
python3 -m unittest discover -s tests -v
```

本地检查需要 Python 3.10+、PyYAML 和 Bash；CI 另运行 ShellCheck。
ROS/Atlas 与真实动作分别验证。安装、GitHub 启用、源码交付和回滚步骤见
[工作流搭建与使用](docs/workflow-setup.md)，贡献规则见 [AGENTS.md](AGENTS.md)。
