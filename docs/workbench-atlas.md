# 工作台现场试用

此候选包含颜色顺序和队尾复查、中央识别画面、机械臂实时相机及三维关节展示。视觉节点独占机械臂自带的一台相机。正式采集期间暂停 Web 预览并重新打开相机，采集结束后恢复预览。

启用语音功能时，按 [语音工作台运行前准备](voice-workbench-preparation.md) 构建和部署包含语音模型的前端。

## 构建

使用 Atlas 的 ROS 2 Humble 和项目现有的 Python 环境。运行目录、模型、视觉和动作配置沿用[项目整合与运行](project-integration.md)的现场参数。内部 `ScanHold` 服务已更新，升级时须重新编译接口、应用和 V4L2 读取程序。升级前关闭旧运行进程并使旧批次及未确认启动请求收敛。

在仓库根目录构建 Vue 和 V4L2 读取程序。需要 Node 22.16.0、npm 10.9.2 和 Linux C 编译器。前端可以在电脑构建后上传 `dist` 目录。

```bash
REPO="$(pwd)"
APP="$REPO/remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting"
(cd "$APP/web" && npm ci && npm run build)
STATIC_ROOT="$APP/web/dist"
cc -O2 -Wall -Wextra -Werror "$APP/v4l2_capture.c" -o /tmp/sorting-v4l2
source /opt/ros/humble/setup.bash
cd "$REPO/remote-robotic-arm/RobotArm/ros2_dofbot_ws"
colcon build --symlink-install --packages-up-to dofbot_sorting dofbot_moveit
source install/setup.bash
```

后端按[项目整合与运行](project-integration.md)初始化候选库并启动，静态目录用上面生成的 `STATIC_ROOT`。工作台读取接口沿用页面凭据，无须取得机械臂控制权。

## 先看预览

停止其他占用相机的程序。选择实际相机编号和支持的像素格式。下面的命令只采集并显示画面，可使用已有现场视觉配置或与相机分辨率一致的离线配置。启动后在工作台选择「实时相机」。

```bash
ros2 run dofbot_sorting sorting_vision --config "$VISION_CONFIG" \
  --image-root "$IMAGE_ROOT" --preview-only --camera "$CAMERA_INDEX" \
  --preview-format mjpg --v4l2-helper /tmp/sorting-v4l2
```

如设备不提供 MJPEG，可选择 `yuyv`。实测确认画面更新、断开及恢复。切换到正式扫描之前先退出预览进程，由正式视觉进程继续独占这台相机。

## 真实分拣

继续使用现场视觉标定、动作配置和 OM 模型。正式扫描先确认固定观察位的六路舵机回读，再关闭预览、重新打开设备取图。标定工作区模糊时最多重取 3 次。清晰后复核六路舵机角度，合格后才推理和归档，再进入定位与抓取。

取像、清晰度和第二次回读共用 10 秒预算。协调器总扫描等待默认 15 秒，包含取像、推理、归档和扫描状态交换。清晰度默认使用校正工作区的灰度拉普拉斯方差 80，按现场光照和镜头成像复测后可用 `--sharpness-min` 调整。失败原因和两次回读可在操作记录及 `scan.json` 的 `capture_evidence` 中核对。[设计与验收用例](observation-capture-revision.md)

按整合运行文档启动数学服务和后端，以下三个进程各使用独立、已加载工作区的 Atlas 终端。`CAMERA_DEVICE` 选择与标定一致的设备，`--preview-format` 同时用于预览和正式取像，支持 `mjpg` 或 `yuyv`。

```bash
ros2 run dofbot_sorting sorting_vision --mode real --config "$VISION_CONFIG" --model "$OM_MODEL" \
  --image-root "$IMAGE_ROOT" --camera-device "$CAMERA_DEVICE" \
  --preview-format mjpg --v4l2-helper /tmp/sorting-v4l2

ros2 run dofbot_sorting sorting_motion --mode real --config "$MOTION_CONFIG"

ros2 run dofbot_sorting sorting_coordinator --mode real --database "$DATABASE" \
  --image-root "$IMAGE_ROOT" --vision-config "$VISION_CONFIG" --motion-config "$MOTION_CONFIG" \
  --motion-timeout "$MOTION_TIMEOUT" --probe-timeout "$PROBE_TIMEOUT" \
  --adoption-threshold "$ADOPTION_THRESHOLD"
```

进入实体作业前检查设备详情和现场摆放，并按既有流程完成低速单步检查。浏览器「开始任务」会发起机械臂动作。现场验证前两次回读的角度、实际取像重开、清晰度及落桶结果。

颜色调度可用同一组红绿积木分别提交两个相反顺序，再单独测试首色缺失。缺失色在首轮后复查，其他颜色应继续抓放。三维视图中同时核对目标基座坐标、计划动作、阶段末真实角度和时间。三维外观采用课程 URDF 的关节层级和简化网格。课程的舵机角度映射需要现场比对姿态。
