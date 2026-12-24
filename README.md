# MechanicalArmOperatingSystem

**项目仓库**：`https://github.com/Xtinerpher/MechanicalArmOperatingSystem`

## 项目简介

基于计算机视觉的智能机械臂垃圾分拣与管理系统，用于软件开发与测试综合实践课程。项目用四色积木模拟垃圾分类：红色为有害垃圾，绿色为厨余垃圾，蓝色为可回收物，黄色为其他垃圾。系统识别的是积木颜色。

操作者通过浏览器选择目标颜色和启动任务。机械臂回到观察位后，相机采集画面，视觉模块识别积木，定位模块将检测框中心转换为机械臂基座坐标。协调器安排抓取、投放和视觉复核，并保存每次扫描和动作的结果。工作台可以切换识别画面、实时相机和三维机械臂视图，也可以查询历史批次。启用语音后，浏览器在本地识别中文，支持报色、开始和停止分拣。

## 快速开始

| 运行方式 | 适用场景 | 环境 |
| --- | --- | --- |
| 浏览器示例 | 查看页面和交互，使用内置示例数据 | Node.js 22.16.0、npm 10.9.2 |
| 电脑端软件联调 | 运行 Vue、FastAPI、SQLite 和协调器，用替身提供图像、预测、逆解和关节回读 | Windows 或 Linux，建议 Python 3.12，另需上述前端环境 |
| Atlas 实机 | 使用真实相机、Ascend OM 模型和机械臂 | Atlas 200I DK A2，ARM64、Ubuntu 22.04、ROS 2 Humble、`ros-arm-env`、Ascend 运行时和 Arm_Lib |

获取源码：

```bash
git clone https://github.com/Xtinerpher/MechanicalArmOperatingSystem.git
cd MechanicalArmOperatingSystem
```

### 构建前端并查看示例

从仓库根目录执行：

```bash
cd remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web
npm ci
npm run build
npm run preview -- --port 4173 --strictPort
```

打开 `http://127.0.0.1:4173/?demo=1`。顶部的场景菜单可切换准备、运行、停止、异常和断线等状态。需要语音功能时，在构建前运行 `npm run prepare:voice`，下载固定版本的中文 Zipformer 模型并准备 WebAssembly 运行文件。部署时保留整个 `dist/`。浏览器需要允许麦克风权限，建议通过 HTTPS 或本机回环地址访问。

### 在电脑运行软件联调

先完成前端构建并回到仓库根目录。Windows PowerShell：

```powershell
py -3.12 -m venv .venv
& ./.venv/Scripts/python.exe -m pip install -r requirements-integration-test.txt
$app = "$PWD/remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting"
$env:PYTHONPATH = $app
$run = "$PWD/artifacts/software-$(Get-Date -Format yyyyMMdd-HHmmss)"
& ./.venv/Scripts/python.exe -m dofbot_sorting.software_runtime `
  --run-dir $run --vision-config "$app/config/vision.synthetic.json" `
  --static-root "$app/web/dist" --port 8765
```

Linux Bash：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-integration-test.txt
app="$PWD/remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting"
PYTHONPATH="$app" .venv/bin/python -m dofbot_sorting.software_runtime \
  --run-dir "$PWD/artifacts/software-$(date +%Y%m%d-%H%M%S)" \
  --vision-config "$app/config/vision.synthetic.json" \
  --static-root "$app/web/dist" --port 8765
```

打开 `http://127.0.0.1:8765/`，申请控制权，选择颜色并开始分拣。运行中可查看识别画面、目标状态和事件。结束后可在运行记录中按批次打开扫描原图和标注图。每次使用新的 `--run-dir`，运行目录保存独立的 SQLite 数据库与图像。退出服务用 Ctrl+C。软件联调不需要 ROS 2 或 Arm_Lib，也不连接硬件。

### 在 Atlas 构建与启动

课程设备将仓库中的 `remote-robotic-arm/RobotArm/` 部署在 `/home/HwHiAiUser/RobotArm/`。启动脚本使用该目录、`/dev/video0` 和指定的 OM 模型路径。换设备时应先核对相机、模型、驱动和路径，再重新核验现场配置。构建电脑将前端完整 `dist/` 部署到设备侧 `ros2_dofbot_ws/src/dofbot_sorting/web/dist/`，Atlas 运行页面无需安装 Node.js。

在 Atlas 上构建，并先做无运动文件检查：

```bash
cd /home/HwHiAiUser/RobotArm
source ros2_dofbot_ws/setenv.sh
python -m pip install --target artifacts/web-deps \
  -r ros2_dofbot_ws/src/dofbot_sorting/requirements-web.txt
bash scripts/build_task17.sh
mkdir -p artifacts
cc -O2 -Wall -Wextra -Werror \
  ros2_dofbot_ws/src/dofbot_sorting/v4l2_capture.c \
  -o artifacts/sorting-v4l2
bash scripts/start-real.sh --check
```

`setenv.sh` 加载 ROS 2、Conda 和可用的 Ascend 环境。启动脚本需要与视觉、动作配置一致的 OM 模型，课程交付路径为 `/home/fourth180_atlas_om_20261030/output/fourth180_bs1.om`。源码中的 `vision.task17.json` 和 `motion.task17.json` 保留 `verified=false`。首次实机启动或现场配置变化后，需要核验相机、标定板、工作区、桶位、夹爪与关节限位，并完成低速空载检查。由现场人员通过启动脚本确认；已有配置需重做时使用 `--setup`。位于 `config/local-source.json` 的历史参数仅供追溯。

设备准备好后，从操作电脑的终端建立 SSH 转发并运行实机入口。将 `USER@ATLAS_HOST` 替换为现场 SSH 用户和地址：

```bash
ssh -t -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 \
  USER@ATLAS_HOST bash /home/HwHiAiUser/RobotArm/scripts/start-real.sh
```

根据终端提示完成现场确认，保持 SSH 连接并打开 `http://127.0.0.1:8765/`。脚本启动工作台和设备服务，操作者在页面申请控制权后才可提交分拣。网页停止请求会阻止后续抓取，已受理动作按当前控制流程结束。现场急停使用设备侧措施。确认设备静止后退出启动终端。批次库、图片、现场配置和日志保存于设备侧 `artifacts/real-system/`。旧版运行库保留供历史查询，正式批次使用 v2 库，启动器不会自动升级旧库。

## 系统架构与接口

Atlas 集中运行视觉、定位、协调、运动学、动作、Web 后端和 SQLite。操作电脑运行浏览器，本机 GPU 用于离线训练。协调器是运行记录的唯一写入方，FastAPI 经 ROS 2 转发控制并提供只读查询，Vue 页面不直接访问舵机。

| 接口或入口 | 职责 |
| --- | --- |
| `sorting_vision`、`/sorting/scan` | 独占相机，透视校正、推理并返回检测候选、模型与图像空间版本以及文件引用 |
| `sorting_motion`、`/sorting/motion`、`/sorting/scan_hold` | 执行观察与抓放，检查六路舵机，返回动作反馈及终态。默认动作模式为 `dry-run` |
| `/kinematics` | 课程运动学服务，使用 AArch64 原生库。正式定位输出为基座坐标毫米，运动学请求按接口换算为米 |
| `sorting_coordinator` | 调度扫描、定位与动作，写入批次、抓取尝试及复核记录，处理停止、断线和结果不明 |
| `sorting_backend serve` | 提供工作台静态页面及 HTTP 接口。会话与控制使用 `/api/v1/session`、`/api/v1/control`、`/api/v1/heartbeat`。查询使用 `/api/v1/snapshot`、`/api/v1/batches` 和 `/api/v1/images/{scan_id}/{kind}` |

### 取像、定位与动作

- 实时预览读取视觉节点发布的最新帧。正式扫描优先使用相机：先核对观察位的五个关节和夹爪，暂停预览并重开相机取新帧。在校正后的标定区域检查清晰度，取到清晰帧后再次核对六路角度。取像流程结束后恢复预览。三维视图复用动作模块的角度数据，并区分计划动作和实测回读。
- `Scan` 用 `batch_id` 和 `scan_id` 关联请求与结果。检测候选包含帧内编号、颜色、分数及整数半开区间框 `[left, top, right, bottom]`。框和标注图采用透视校正坐标，原图独立保存；同一扫描目录包含 `original.png`、`annotated.png` 和 `scan.json`。正常无候选返回 `OK` 和空列表，取像、推理、写图失败各有独立状态。
- 定位和抓放复用课程原型的透视几何、平面定位、普通逆运动学及示教桶位。每次抓放求解一次，按十一步六舵机序列执行。勾选和语音只指定目标颜色集合，每色一件。协调器在当前扫描中按基座 Y 坐标选择可定位目标，同 Y 时优先高置信度。
- 正常抓放后用连续两次新扫描复核目标，实际正确投放由现场人员核验。若动作或通信结果不明，停止发出新动作并进入人工核对。若启动请求的响应丢失，页面按原请求编号查询受理结果，避免重复启动。

## 目录与离线视觉

| 路径 | 内容 |
| --- | --- |
| `remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/` | 分拣应用、运行配置和应用测试，`web/` 是 Vue 工作台 |
| `remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_info/` | ROS 2 消息、服务和动作接口 |
| `remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_moveit/` | 课程运动学服务、URDF 和模型资源 |
| `remote-robotic-arm/RobotArm/scripts/` | Atlas 构建、数学验证及实机启动脚本 |
| `vision/` | 静态 HSV 基线、YOLOv5s 训练与导出入口、Atlas 独立推理 |
| `docs/`、`course-material/` | 需求、设计、接口、验证记录及课程资料 |
| `scripts/ci/`、`tests/` | 静态检查和仓库测试 |

HSV 基线只对静态图片做颜色分割，输出区域框和轮廓填充率。可在仓库根目录用 `python -m pip install -r vision/requirements.txt` 准备依赖，再用 `python -m vision.generate_samples --output-dir <新样例目录>` 和 `python -m vision infer --input <图片或目录> --output-dir <新输出目录>` 运行。YOLOv5s 在电脑端训练、导出 ONNX 后转换为 Atlas 可用的 OM。使用 `vision/deployment/infer_atlas.py` 可单独检查图片或相机识别。模型版本清单和标注规范位于 `docs/vision/`，权重、图像数据和生成产物单独管理，开发时可在本地 `datasets/` 组织原图和标注。

## 测试与课程验收

在仓库根目录执行以下检查。应用和后端测试使用 `requirements-integration-test.txt` 中的依赖，静态检查需要 Python 3.10 或更高版本、PyYAML 和 Bash：

```bash
python scripts/ci/fast_checks.py
python -m unittest discover -s tests -p test_backend.py -v
python -m unittest discover -s remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/test -v
```

在前端目录运行 `npm test`、`npm run typecheck` 和 `npm run build`。完整工作流测试依赖 Linux。Atlas 上加载已构建的 ROS 2 工作区后，可运行 `ros2 run dofbot_sorting sorting_smoke` 检查替身服务，或在设备端执行 `bash scripts/validate_task17.sh` 核对运动学。替身结果验证软件接口和流程，物理行为由实机记录证明。

| 项目 | 课程验收目标 |
| --- | --- |
| F1 识别 | 独立测试每色至少 20 个实例，`mAP@0.5 ≥ 0.75`。Atlas 预热后测 100 帧，纯推理 `P95 ≤ 300 ms` |
| F2 分拣 | 3 批共 12 件，至少 10 件正确投放，无故障单件平均耗时不超过 30 秒 |
| F3 工作台与记录 | 指令终态或结果不明记录覆盖率 100%，至少 20 条事件的显示延迟 `P95 ≤ 1 s`，重连后状态一致 |
| F4 异常处置 | 识别、动作和通信各注入 2 次故障，6 次均按约定处置并记录原因，核对 3 秒标记目标 |

项目小组已确认验收测试通过，正式验收记录尚待同步。上表为课程验收目标，现场逐项实测数据以更新后的验收记录为准。

历史测试记录包括浏览器、FastAPI 和 SQLite 的设备替身联调，以及 Atlas 环境构建、历史图片 OM 推理和运动学检查。此前软件测试中，68 条事件的显示延迟 P95 为 852.73 毫秒，6 次故障均有处置记录，其中页面失联后进入停止中的时间为 8.460 秒。

## 维护与排查

本仓库由课程项目小组维护，分别负责视觉、标定与任务协调、动作执行及 Web 和记录。复现问题时记录源码提交、运行方式、平台和配置版本；涉及扫描或动作时同时记录相应编号。按软件检查、ROS 2 接口、Atlas 现场测试的顺序定位，具体流程和协作约定见 `docs/workflow-setup.md` 与 `AGENTS.md`。

页面显示未就绪时，先确认控制权、相机占用、模型文件和配置摘要。页面无法启用语音时检查 `dist/voice/sherpa/`、麦克风权限及访问来源。软件联调请使用新运行目录；实机回退前先结束或核对未决批次，确认设备静止，再切换到已验证的部署版本。
