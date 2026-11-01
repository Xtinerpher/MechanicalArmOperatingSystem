# MechanicalArmOperatingSystem
基于计算机视觉的智能机械臂垃圾分拣与管理系统

项目面向 Atlas 上的视觉识别、机械臂分拣与任务记录；需求与验收见
[需求报告](docs/需求报告.md)，当前设计见 [概要设计](docs/概要设计.md)。

视觉与定位对接见 [视觉扫描接口契约](docs/vision-scan-contract.md)：沿用 Scan 服务和相机原图坐标，区分已有约定与待团队审阅细则。既有离线视觉、训练和独立 Atlas 推理成果见 [视觉模块说明](vision/README.md)；它们尚未接入正式 ROS 扫描服务。模型、数据和环境另行提供，不提交 Git。

先运行不依赖设备的工作流检查：

```bash
python3 scripts/ci/fast_checks.py
python3 -m unittest discover -s tests -v
```

本地检查需要 Python 3.10+、PyYAML 和 Bash；CI 另运行 ShellCheck。
ROS/Atlas 与真实动作分别验证。安装、GitHub 启用、源码交付和回滚步骤见
[工作流搭建与使用](docs/workflow-setup.md)，贡献规则见 [AGENTS.md](AGENTS.md)。
