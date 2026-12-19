# RobotArm 整合记录

## 2026-12-19 验收交付

现场操作者反馈已完成实物验收。以下 12 月 18 日记录按开发阶段保留，不代表逐项实物测试报告。已明确反馈蓝色积木抓取成功；未单独统计各色落桶率或最终分拣耗时。

仓库中的设备端目录为 `remote-robotic-arm/RobotArm/`，对应 Atlas `/home/HwHiAiUser/RobotArm/`。在该目录下运行以下脚本。先准备 ROS、Ascend、OM 模型、Web 依赖与静态资源，构建工作区与 V4L2 取像程序，使用 `bash scripts/start-real.sh --check` 检查。运行数据库、现场核验副本、口令、模型、图片与构建产物不随源码交付。源码配置保持 `verified=false`，新部署须现场核验。

## 2026-12-18 整合环境

本机工作目录为 `/home/HwHiAiUser/RobotArm`。直接使用 `ros2_dofbot_ws`。兼容路径 `remote-robotic-arm/RobotArm/ros2_dofbot_ws` 指向同一目录。`RoboticArmPrototype` 只用作来源。该目录的服务与本项目的 ROS 接口版本不同，请在新终端加载本目录的环境。

## 实机统一入口

电脑只需一个交互式终端，保持连接：

```bash
ssh -t -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 root@192.168.137.100 bash /home/HwHiAiUser/RobotArm/scripts/start-real.sh
```

首次现场核验标定、桶位、限位、空载单步和净空，确认后输入 VERIFIED 并填写实测参数。每次核对现场安全后输入 START，依次启动运动学、视觉、动作、协调器、Web，不主动提交批次。看到就绪提示后访问 http://127.0.0.1:8765/，申请控制权并开始任务。自动重抓会连续运动，先从单色开始。结束前在网页停止，确认静止后在启动终端 Ctrl+C；不是急停。不要并行运行原型或其他控制端。

参数副本、日志、图片和同一个 v2 records.sqlite 保留在 artifacts/real-system/。脚本后追加 --setup 可重新核验，--check 只核对文件。已通过 Atlas 文件检查和隔离 ROS 替身启动、退出、重复服务拦截测试，尚未进行实机启动或抓取验收。

## 自动抓取与反馈 · 2026-12-18

勾选与语音只指定目标集合，每色一件；每轮在当前有效扫描中按基座 Y 从小到大选取可定位目标，同 Y 优先高置信度。抓后仍可靠检出就重新定位、重新排序，不轮换。非目标色不影响完成。全批抓取预算为 max(3, 2 × 目标色数)，先复核最后一次再判上限。动作正常结束后连续两次新扫描均无该色候选才判成功；低分候选会打断连续计数，已成功颜色可靠重现则重新纳入目标。始终未抓过的缺失色不能算成功。连续 3 次未可靠检出待抓目标、次数用尽仍未完成、同色多个可靠候选、无法安全定位或设备异常进入人工核对。超时、执行失败、动作未知不重发。

- `motions.completed` 仅指动作结束。`grasp_attempts` 按指令保存尝试和复核；`events` 记录六阶段与各次复核的扫描编号。`targets.completed` 在 v2 表示视觉复核通过，不证明正确落桶。人工逐色结论与备注写入 `review_note`，不覆盖 `machine_reason` 和原始尝试。关闭异常后不续跑。
- 正式批次需初始化新的 v2 库，旧 v1 库只兼容查询，不自动升级。已存在未决任务时先现场处理，不用换库绕过。工作台沿用约一秒轮询快照；瞬时阶段可能跳过显示，按事件查看。实物尚未验证。操作命令见 设备端 `artifacts/RobotArm-验收命令.md`。
- `artifacts/loop-verified.log`：Atlas 162 项通过。前端 39 项通过，生产构建完成。`artifacts/loop-ui-vxNHJSuw/` 下三套新建替身库均通过浏览器及数据库核对：normal 四色 9 扫 4 抓，retry 单色 4 扫 2 抓，stuck 单色 4 扫 3 抓后人工关闭；六阶段逐次入库，外键与完整性正常。未启动实体设备。`artifacts/before-report1218.tar` 为改造前应用源码与静态页面备份，不含业务库。

## 运行与复测

```bash
cd /home/HwHiAiUser/RobotArm
source ros2_dofbot_ws/setenv.sh
APP="$PWD/ros2_dofbot_ws/src/dofbot_sorting"
ros2 run dofbot_sorting sorting_smoke
bash scripts/validate_task17.sh
PYTHONPATH="$PWD/artifacts/test-deps:$PYTHONPATH" python -m unittest discover -s "$APP/test"
```

以上只测试服务和软件。需要重新构建时，在新终端从本目录执行 `bash scripts/build_task17.sh`。V4L2 程序位于 `artifacts/sorting-v4l2`。Web 依赖安装在 `artifacts/web-deps`，使用本项目环境脚本加载。前端和语音文件在 `$APP/web/dist`。

独立软件演示使用新目录及模拟设备，在本机 8765 端口提供页面。请勿与关节调试面板同时运行。

```bash
ros2 run dofbot_sorting sorting_software --run-dir "$PWD/artifacts/demo-$(date +%Y%m%d-%H%M%S)" \
  --vision-config "$APP/config/vision.synthetic.json" --static-root "$APP/web/dist" --port 8765
```

## 新标定与执行边界

正式配置为 `$APP/config/vision.task17.json` 和 `$APP/config/motion.task17.json`。观察位 `[86,129,0,0,90]`，XYT 阈值 130，四角来自 `Camera_Cal/config/dp.bin`。视差、侧边、顶面和抓取偏移采用 `dofbot_garbage_yolov5/config` 的 1.1.0 参数。正式定位直接调用 `BoardCoordinates.bbox_to_base`，转换为毫米后检查板面范围。名义板面 Z 为 0，IK 求解器内部按 20 mm 夹取中心计算。`local-source.json` 是旧版历史记录。

应用按基座 Y 自动选择目标，保留双回读、图像归档和动作失败阻断。正式数学服务命令为 `ros2 run dofbot_moveit dofbot_server --ros-args -r trial_service:=/kinematics`。`setenv.sh` 设置本机 ROS 域 83。独立数学验证使用 84。不要同时运行课程分拣、调试面板与正式设备节点。

**两份配置均保留 verified=false。** 尚未复核现场摆位、相机方向、关节限位、真实工作区及安全净空。实机启用前须单独核验。视觉配置变更后须同步动作文件内的 `vision_config_sha256`。本次没有启动实体动作或采集实时画面，没有改动既有运行数据库。投放结果须独立记录。

## 来源及证据

- 本地 d3066f1 工作区含语音静态路径和 ROS 框整数转换的未提交修改。474 个项目文件和 25 个构建文件的来源摘要在 `artifacts/local-source-digests.json`。整合后的接口、代码及测试有适配差异。
- 原型 4d38f2ccbd8bcd6ec08ef846c9ca1c7dbebe71e4。`artifacts/sources/Robotic-Arm-Prototype-1.1.0.zip` 的 SHA256 为 `b9394ea5bcbf4979d8e215835b2bd28e805a3eda6138559c632348021978816b`。原型说明保留在 `README-prototype.md`。额外面板位于 `local-tools/joint-panel`。本机原型笔记本的代码单元与 ZIP 相同。
- 4 包构建见 `artifacts/build-110.log`。构建有系统 Python 与 Conda 库路径、setuptools 警告。前端 35 项通过。正式项目 155 项通过，见 `artifacts/sorting-verified.log`。ROS 替身测试通过，见 `artifacts/ros-smoke.log`。原型 57 项通过，含 7 项实际 IK/FK 服务测试，见 `artifacts/task17-test.log`。
- 历史图 `Camera_Cal/images/193.jpg` 用真实 OM 推理检测到蓝色候选，置信度 0.9542。首次推理含加载约 44 秒，已在 ROS 服务启动前增加三次预热。复测推理约 152 ms，文件扫描整体约 320 ms。该时间不包含相机和舵机。见 `artifacts/vision-offline.log`、`artifacts/vision-warm.log`。
- 离线样例坐标 (8.563, 240.328) mm 通过 `/kinematics` 求解，四桶各 11 条模拟指令角度与时长均匹配原型。复测使用 `ROS_DOMAIN_ID=85 python artifacts/check_dry_110.py`。记录见 `artifacts/ik-dry-run.log`。
- 原目录完整备份 `/home/HwHiAiUser/RobotArm-backup-20261218-110/before.tar`，SHA256 为 `0cf3e7ed73c6ba2fc441cefbb3469ff4004ba7269b90339b8e65ed9d6014b629`。如需恢复，先停用目标工作区并另存现状，再将备份解至空目录核对，避免新旧源文件混用。

- 9 个课程笔记本已改为从本目录加载 arm_basic。临时软件服务已核对首页、监控、记录、配置、语音 worker 和 WASM 共 6 个 HTTP 入口，见 `artifacts/web-static-check.log`。

### 2026-12-18 四色桶位更新（J1–J5，度）
黄 [130,43,26,52,89]，绿 [145,65,15,38,89]，蓝 [33,48,37,23,89]，红 [47,39,42,42,89]。未实机验证；旧配置：`artifacts/bins-85uz4vds`。

### 2026-12-18 视觉预检线程修复
YUYV 下出现 ACL 107002，视觉节点改为单线程执行器，确保预热与推理回调同线程。替身线程检查修复前失败、修复后通过；视觉测试 29 项及启动静态检查通过。待真实首帧和 OM 复验。备份 artifacts/vision-thread-13u1po50。

### 2026-12-18 偶发 I²C 错误与独立观察位恢复
正式 sorting_motion 的 Arm_Lib 0.0.5 实例保护单路和两种六路写入。明确地址未应答 ENXIO 或仅暂存时长失败（EIO/EREMOTEIO）可间隔 50 ms 补发失败事务，最多补发两次；目标是否生效不明时阻断，不重复发动作。回读每路最多三次，间隔 200 ms；角度超差等待 200 ms 再复读一次，不重复移动。最终观察容差 1°，中间步骤仍按配置。
实机页面顶部「设备与恢复」：现场核对并关闭原批次后取得控制权，重新检测，确认夹爪已打开、空载、安全净空及可经直立姿态返回，30 秒内人工确认恢复。重读姿态后执行，成功不续抓，不改原批次。未知通信超时不可自动解锁。设备操作、重试、动作回读由协调器另存 artifacts/real-system/device-events.sqlite（首次正式启动创建）。备份 artifacts/iic-backup-Hu1I6A/before.tar.gz。Atlas 隔离域 168 项通过；前端 39 项与构建通过；SDK 三种方法以假总线验证，HTTP→ROS→假执行器→临时库验证通过。未启动实机服务，不代表实际 I²C 已恢复，未验证物理路径和落桶。

### 2026-12-18 分拣回读节拍
批次 af265615 的 sort 22.73 s，12 轮正常回读，未触发重试。取像分数 118.76 → 74.98/75.68/76.99/75.21，复核未通过；不据此认定投放。正式驱动按 1.1.0 verify_joints 在六路间等待 5×30 ms，替换 6×120 ms，保留逐步六路回读和稳定等待。模拟固定等待由 22.24 s 变为 15.40 s，不含 IK、总线和 ROS。Atlas 隔离域 35 项通过，未重启实机，实际耗时和现场清晰度仍待复测。备份 artifacts/cycle-backup-9LcC98/before.tar.gz。

### 2026-12-18 原型关键动作回读
sort 保留动作前六路读取和第 3、4、7、11 步后的六路检查，未回读的步骤只展示计划动作，不冒充实测。沿用 200 ms 稳定等待、取像双回读和独立恢复校验。无重试时模拟固定等待 14.35 s，非实测周期。远端替身测试 39 项、前端 39 项通过，未重启服务。备份 artifacts/key-read-JqHFpN/before.tar.gz。批次 af265615：现场人员确认蓝色抓取成功、仅余黄色且画面清晰；原视觉复核不通过的记录保持不变。清晰度阈值未改。

### 2026-12-18 Task17 多区域清晰度复核
允许积木覆盖中央十字。仅 task17-1.1.0-86-129 使用 task17-board-lines-v1：在校正图上搜索顶部、右侧边框与十字共七区，按双侧对比度、颜色和线条一致性排除遮挡，至少两区，取区域分数的下中位数。下限 max(120, sharp)，不是旧的全图拉普拉斯方差；120 是本次两张存档和合成模糊试验的初始值，不是现场核定值。原全图分数、区域分数和方法记入 capture_evidence，保留四帧预算及前后回读。遮挡十字模拟分数 212.82 / 163.74，原图加模糊为 50.30 / 59.67。37 项隔离测试通过，未启动或重启真实设备服务。单黄、空场和实际失焦尚需现场复测。备份 artifacts/board-focus-jr75LP/before.tar.gz。
