# 工作台现场试用

此候选包含颜色顺序和队尾复查、中央识别画面、机械臂实时相机及三维关节展示。机器使用自带的一台相机。视觉节点运行单一 V4L2 取流，向 Web 发布预览，并从同一份原始流选择正式扫描帧。

启用语音功能时，按 [语音工作台运行前准备](voice-workbench-preparation.md) 构建和部署包含语音模型的前端。

## 构建

使用 Atlas 的 ROS 2 Humble 和项目现有的 Python 环境。运行目录、模型、视觉和动作配置沿用[项目整合与运行](project-integration.md)的现场参数。本候选增加了内部 `ScanHold` 服务，因此要重建接口和应用。升级前关闭旧运行进程并使旧批次及未确认启动请求收敛。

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

可在视觉进程关闭时读取一帧头部，初步识别设备的时间戳标志。下列命令使用已确认的设备路径、实际宽高和像素格式，仅打开相机。

```bash
/tmp/sorting-v4l2 "$CAMERA_DEVICE" "$FRAME_WIDTH" "$FRAME_HEIGHT" "$FRAME_FORMAT" \
  | python -c 'import struct, sys; t,f,n,b = struct.unpack("=QIII",sys.stdin.buffer.read(20)); print("timestamp_ns",t,"flags",hex(f),"sequence",n,"bytes",b)'
```

V4L2 标志中，`flags & 0xE000 == 0x2000` 为单调时钟，`flags & 0x70000` 为 `0x10000` 表示 SOE，为 `0` 表示 EOF。该命令只显示设备自报的标志。正式采集仍需使用下一节的现场曝光和保持证据。

## 正式扫描的实测配置

真实批次需要一份现场测量的 JSON 文件。用同一份文件启动视觉、动作和协调节点。以下字段由实际的相机、标定和硬件保持测量确定。

动作节点用五个关节和夹爪的实际回读与动作配置中的固定目标角逐路比较，确认已到观察位时跳过重复归位。曝光期间的保持判定沿用同一组固定目标角和观察位容差，再计入采集配置中的角度余量，并核对曝光前后两轮回读的时间范围。

| 字段 | 填写依据 |
| --- | --- |
| `verified`、`measurement_record` | 实测通过后设置为 `true`，并填写对应台架记录的编号或路径。 |
| `vision_sha256`、`motion_sha256` | 当前视觉、动作配置文件的 SHA-256 小写十六进制值，可通过 `sha256sum` 获取。 |
| `device`、`pixel_format` | 选定的相机设备绝对路径，优先使用稳定的 `/dev/v4l/by-id/…`，以及实际验证的 `mjpg` 或 `yuyv`。 |
| `timestamp_source` | 实测确认的 V4L2 单调时钟曝光起点 `soe` 或帧结束 `eof`。 |
| `exposure_before_ns`、`exposure_after_ns` | 相对原生时间戳的最早、最晚界限，正整数纳秒。覆盖完整曝光、传感器滚动快门和测量误差。EOF 必须实测读出与曝光起止的偏移范围。 |
| `max_pose_gap_ns`、`pose_margin_deg` | 两轮必要通道回读允许的最大覆盖区间，以及该区间内的姿态偏差与读数误差的合计上界。由独立姿态观测确认，应小于软件观察位容差。 |
| `capture_timeout_s`、`sharpness_min` | 单次正式取帧时间预算和标定区域拉普拉斯方差阈值。总扫描超时还需要容纳通信、推理和归档。 |

现场证据须覆盖相机驱动、曝光设置、分辨率、取流模式、标定版本及动作配置。可使用同步光信号核验曝光时刻，以独立带时间的姿态测量核验观察位保持。应用读到画面的时间仅用于观察预览更新。舵机串口逐路采集，观察位保持期间禁止其他程序发运动命令。现场实测还须核对保持期间的机械偏差及急停、供电状态。预览模式可用于设备曝光来源或姿态保持证据尚未查明时查看相机。

已创建现场配置后，按整合运行文档启动运动学、后端以及以下三个进程。每条命令在独立、已加载环境的终端运行。

```bash
ros2 run dofbot_sorting sorting_vision --config "$VISION_CONFIG" --model "$OM_MODEL" \
  --image-root "$IMAGE_ROOT" --capture-profile "$CAPTURE_PROFILE" \
  --v4l2-helper /tmp/sorting-v4l2

ros2 run dofbot_sorting sorting_motion --config "$MOTION_CONFIG" --mode real \
  --capture-profile "$CAPTURE_PROFILE"

ros2 run dofbot_sorting sorting_coordinator --mode real --database "$DATABASE" \
  --image-root "$IMAGE_ROOT" --vision-config "$VISION_CONFIG" --motion-config "$MOTION_CONFIG" \
  --capture-profile "$CAPTURE_PROFILE" --scan-timeout "$SCAN_TIMEOUT" \
  --motion-timeout "$MOTION_TIMEOUT" --probe-timeout "$PROBE_TIMEOUT" \
  --adoption-threshold "$ADOPTION_THRESHOLD"
```

进入实体作业前先检查设备详情及现场摆放，按项目原有流程完成低速单步检查。浏览器「启动批次」会实际发起机械臂动作。实测时对照三个证据，观察位有效回读结束后才开始曝光，整个曝光期间保持观察位，清晰度检查排在最后。归档文件 `scan.json` 的 `capture_evidence` 给出目标采纳所用的帧、观察和曝光后读数，以及失败原因。

颜色调度可用同一组红绿积木分别提交两个相反顺序，再单独测试首色缺失。缺失色在首轮后复查，其他颜色应继续抓放。三维视图中同时核对目标基座坐标、计划动作、阶段末真实角度和时间。三维外观采用课程 URDF 的关节层级和简化网格。课程的舵机角度映射需要现场比对姿态。
