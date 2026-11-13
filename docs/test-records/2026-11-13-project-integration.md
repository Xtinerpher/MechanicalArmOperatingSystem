# 2026-11-13 项目整合验证

## 范围与环境

在独立 `codex/project-integration` 工作树完成本地合并与适配。来源、配置和命令见 [整合运行文档](../project-integration.md)。本轮不推送、不修改 CI/CD、不初始化或迁移用户已有数据库，不连接 Atlas 或实体设备。

Windows 软件环境为 Python 3.12.14，局部安装 `requirements-integration-test.txt`；NumPy 2.2.6、OpenCV headless 4.11.0.86、Pillow 11.2.1、FastAPI 0.115.12、Pydantic 2.11.7、httpx 0.28.1。离线视觉使用已有 Python 3.14.5 环境。前端为 Node 22.16.0 / npm 10.9.2，依赖保持已有 package-lock。没有安装全局依赖。

本地证据目录为 `D:\Code\PythonProject\MechanicalArmOperatingSystem-integration-evidence`。临时数据库、PNG、日志、浏览器输出和局部依赖位于该目录，不入 Git。

## 实际执行结果

| 检查 | 结果 | 证据与边界 |
| --- | --- | --- |
| 应用包 unittest | 132 项，109 通过、23 跳过 | `application-tests-final.log`；ROS/DDS 等目标环境缺失的测试明确跳过 |
| 其中完整协调器 | 17 项通过 | 新扫描、四色闭环、一次复查、低分、同色歧义、越界、故障、停止、失联、重启和发送竞态 |
| 其中动作配置 | 4 项通过 | 历史参数不可运行、synthetic 不可 real、四桶完整性、配置摘要与平面匹配 |
| 既有离线视觉 | pytest 54 项通过 | `offline-vision-pytest.log`；使用已有视觉环境，不是本轮新训练或 Atlas 推理 |
| Vue Vitest | 27 项通过 | 协议、Bearer、request_id、查询后收敛、不重发、正常在途竞态、核对失败继续查询 |
| 前端生产构建 | 通过，包含 vue-tsc 检查 | `frontend-build.log`；静态产物不入 Git |
| 源码、JSON/XML、Markdown 与 shell 语法 | 426 个路径通过 | `fast-checks-final.log`；明确解析到 Git Bash，ShellCheck 未安装，未声称通过 ShellCheck |
| 全仓库既有 unittest | 未全部通过 | `repository-tests-01.log`：67 项，9 条 failure、1 条 import error、1 项 skip；涉及 Bash 解析、Linux fcntl、POSIX shebang/信号环境，保留原始失败记录 |

全仓库门禁的原始 Windows 运行把 bash 解析到不可用 WSL。证据脚本 `run_fast_checks.py` 仅在本次进程中将 shell 检查的可执行文件明确指向已有 `D:\Program Files\Git\bin\bash.exe`，其余检查继续运行原仓库脚本，未修改 CI/CD。Linux fcntl/信号/可执行脚本测试没有通过改变断言或模拟 Linux 环境来补写成功；仍须 Linux/Humble 复验。Docker 客户端存在，但本机 Linux Docker daemon 不可用。

## 真实前后端浏览器检查

Playwright 打开的是真实生产 Vue 页面，由真实 FastAPI 提供 API 和静态资源；SQLite 为 create-only 新临时库。协调器、扫描预后处理、归档、定位及本地动作策略真实运行；相机像素、模型预测、IK 和舵机回读为受控替身，无 ROS、OM 或设备访问。

| 场景 | 实际观察 |
| --- | --- |
| 初始身份及显式申请 | 初始只读、启动不可用；申请后可控制 |
| 空闲心跳 | 浏览器保持空闲超过 10 秒租期后仍可启动，不靠轮询续租 |
| 四色批次 | 页面显示 4/4 动作完成；数据库每色独立目标，4 次不同扫描、8 个终结动作 |
| 原图、标注图与历史 | 两幅 PNG 实际解码为 640 宽，历史查询能读取同一批次 |
| 两个标签页 | 第二页初始只读，申请时被本地锁阻止，未抢占控制权 |
| 停止 | 页面变已停止；未处理目标有跳过原因，不继续选新目标 |
| 断线、重连与过期 | 离线显示连接不可用并禁用控制，保留此前状态；重连为只读，显式申请后可重新操作 |
| unknown 及异常关闭 | 替身 sort 返回 unknown，批次 needs_review；填写检查说明关闭后为 stopped，目标 unknown 与异常标记仍保留 |
| 启动响应丢失 | POST 已由真实后端受理，仅丢弃其响应；浏览器查原请求后显示真实批次，恰好 1 次 control POST、1 次原请求 GET，无重复启动 |

自动脚本 `web/scripts/verify-integration.js` 对响应丢失、批次、两幅 PNG 和历史执行 7 项断言。最终 `browser-integration-final.log` 返回全部 passed，批次 `442aa8c40e484da3acefdffdb5af5131`，control_posts=1、request_queries=1。响应故障来自将真实 POST 转发成功后 abort，不是固定响应替代后端。该故障产生预期的 ERR_FAILED；离线场景产生预期网络错误，不将其计为产品正常运行错误。

最新源码与生产构建又在新目录 `browser-final-01` 复验，`browser-current-runtime.log` 的七项断言全部通过，批次 `bc6ac17d945f46dc81e023fedb05b9ce`，仍为一次 POST、一次原请求 GET。只读数据库汇总 `browser-database-evidence.json` 的 `latest_source` 项确认四个目标完成、四次扫描、四次 observe 与四次 sort 终态。后端重启换签名后，无待核对请求的页面也能恢复只读并再次申请控制权。

截图包括 `output/playwright/four-color-completed.png` 与 `integration-history.png`。初次响应丢失检查暴露页面未退出准备表单的问题，修正后同场景通过；早期失败日志仍保留。最新服务经 Ctrl+C 输出 application shutdown complete，无关闭异常；本任务三个服务进程均已退出，专用浏览器会话已关闭，详见 `software-shutdown-final.log`。PTY 工具在 Ctrl+C 后返回退出码 1，未将它表述为退出码 0。

## 本地核心对照

来源压缩包 SHA256、文件映射见 [本地核心接入](../local-core-integration.md)。`compare_core.py` 和 `compare_core.json` 表明：固定图透视像素相同，SDK 边界 FP16 输入相同，四点 XY 与本地公式一致，四色各十一条联合六舵机指令及夹爪、持续时间一致。

这些结果没有验证真实模型输出或 AArch64 原生 IK/FK。新增逐阶段回读检查的软件通过不能证明实体到位；固定历史桶位不能证明当前工作台可达。模型过滤、NMS 和整数框处理的差异仍需在真实模型相同输入下检查。

## 尚未完成

1. Linux 全仓库门禁、Humble 构建和真实 DDS 服务/Action 往返。
2. Atlas ARM64 原生库、IK/FK 已知样点、相机、模型运行时及相同输入输出比较。
3. 当前现场标定、观察姿态、毫米平面、工作区、关节限位与配置摘要。
4. 真实低速单步、单件、多位置、三批十二件及实际投放核验。
5. F1 精度与 Atlas 百帧耗时，F2 分拣成功率，F3 至少 20 次展示延迟，F4 约定六次故障验收。

本轮可交付的是已验证软件边界的本地整合候选，不能关闭平台 Issues、宣布 main 已接受或标记实体课程验收通过。
