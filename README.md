# MechanicalArmOperatingSystem
基于计算机视觉的智能机械臂垃圾分拣与管理系统

项目面向 Atlas 上的视觉识别、机械臂分拣与任务记录；需求与验收见
[需求报告](docs/需求报告.md)，当前设计见 [概要设计](docs/概要设计.md)。

Web 后端、SQLite 初始化、HTTP 接口及协调器接入见
[后端联调说明](docs/backend-api.md)。当前独立控制服务默认未就绪，不执行硬件动作。

先运行不依赖设备的工作流检查：

```bash
python3 scripts/ci/fast_checks.py
python3 -m unittest discover -s tests -v
```

本地检查需要 Python 3.10+、PyYAML 和 Bash；CI 另运行 ShellCheck。
ROS/Atlas 与真实动作分别验证。安装、GitHub 启用、源码交付和回滚步骤见
[工作流搭建与使用](docs/workflow-setup.md)，贡献规则见 [AGENTS.md](AGENTS.md)。
