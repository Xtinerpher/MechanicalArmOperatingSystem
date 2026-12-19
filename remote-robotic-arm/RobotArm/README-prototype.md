# Robotic Arm Prototype

## What does this do?

任务 14–16 的笔记本保留在 `arm_basic/`、`arm_cv/`。任务 17 新增
`ros2_dofbot_ws/src/dofbot_garbage_yolov5/`，按课程串联相机透视校正、
YOLOv5 OM 推理、ROS2 逆运动学和按颜色分拣。

`v0.1.0` 已验证黄色积木在一个位置的完整抓放；其他位置须按
[单块验收步骤](docs/task17-single-block-acceptance.md) 分步确认。
2026-11-18 的开发工作区已通过当前绿色积木位置的不间断自动抓取验证，
用户随后确认准确 `sort` 验收完成；配置、实测数据与覆盖边界见
[设备验证记录](docs/task17-validation.md#当前观察位下的自动-sort-验收2026-11-18)。
视觉坐标修正积木顶面的视差和侧边偏差；逆解按积木中心上方 20 mm 求夹取中心，
近处在手指根部夹取，远端靠近指尖，并保持两指与标定框的边平行（#9）。
标定框内只有十字以远约 5 cm 外（视觉识别不到）不可抓。

## Why should I care?

本项目将 Atlas 推理、视觉坐标换算和机械臂控制串成可检查的分拣原型，
便于继续开发智能垃圾分拣。
软件测试、数学可达性和现场抓放分别验收，避免将服务有解视为抓取成功。

## How do I use it?

### 构建与环境

以下命令在 Atlas 上执行，工作区为 `/home/HwHiAiUser/RobotArm`。
使用已有的 `ros-arm-env`、ROS2 Humble、CANN 和 Arm_Lib；不需要重新转换模型。

```bash
cd /home/HwHiAiUser/RobotArm
bash scripts/build_task17.sh
source ros2_dofbot_ws/setenv.sh
```

构建脚本按顺序构建 `dofbot_info`、`dofbot_moveit`、
`dofbot_garbage_yolov5`。旧构建缓存保留在
`artifacts/pre-task17-20261105/`。每个新终端均需 source 环境脚本。

### 先预览

```bash
ros2 run dofbot_garbage_yolov5 main --mode preview --headless --frames 30
```

默认模式也是 `preview`；它不创建机械臂驱动、不发送动作。有桌面时去掉
`--headless` 可查看窗口，按 q 退出；`--frames 0` 持续运行。
每次打开相机先丢弃 30 帧，让曝光和白平衡稳定；模型预热 3 次。

预览保存原始图 `artifacts/task17/raw.jpg`、校正标注图
`preview.jpg` 和最后一帧的 `latest.json`。
JSON 包含颜色、xyxy 像素框、置信度和以米为单位的抓取目标。
`--image /path/to/raw.jpg` 可替代相机，但输入必须是原始相机图，
程序仍会使用现场标定做透视变换。

要同时检查逆解，先在另一个已 source 环境的终端启动数学服务：

```bash
ros2 run dofbot_moveit dofbot_server
```

然后执行：

```bash
ros2 run dofbot_garbage_yolov5 main --mode preview --headless --frames 30 --check-ik
```

预览与分拣均使用普通 `ik`，目标高度字段固定为 `0.0`。
服务端把积木中心上方 20 mm 当作夹取中心，近处按 0.10 m 工具长度、远端依次放宽到
0.11、0.12 m；课程 Roll 无有效逆解时，在 -160°～-90° 间按 5° 换姿态。Yaw 跟随底座，
5 号舵机另算使两指与框边平行；FK 复核腕部和夹取中心误差均 ≤ 2 mm。
JSON 中的 `ik` 标明解算结果。
另可单独运行 `python scripts/check_task17_ik.py` 检查默认高度的九点逆解，
结果写入 `artifacts/task17/ik-grid.json`。
两种检查都只请求数学解算，没有有效逆解的点会标明错误。

### 标定与坐标

读取已有 `Camera_Cal/config/XYT_config.txt` 和 `dp.bin`。
观察位是 `[x, y, 0, 0, 90]`，其中 x/y 是标定时的 1、2 号舵机角度。
标定后底座和地图须保持原位。当前保存的本机观察位为 `[86,129,0,0,90]`，
阈值为 `130`；重新标定后以 `XYT_config.txt` 和配套的 `dp.bin` 为准，
不复用历史观察位或其他标定批次的轮廓点。

任务 17 配置均在 `ros2_dofbot_ws/src/dofbot_garbage_yolov5/config/`：

| 文件 | 内容 |
| --- | --- |
| `board.json` | 实测框宽、深各 0.16 m；转轴中心到近边 0.20 m；中线对正底座 |
| `offset.txt` | x/y 抓取偏移，单位米；视差修正后实测为 0.0066、0.0040 m |
| `parallax.json` | 视差修正：比例、投影中心（米）、积木顶面像素尺寸、侧边修正项及拟合时的观察位 |
| `coco_names.txt` | 模型类别顺序 red、green、blue、yellow |
| `bin_poses.json` | 本机四色放置位置，已录入本次提供的角度，不使用旧桶位角度 |

640×480 校正图左侧为 -x、下边为近边。透视校正只对板面准确；
检测框框住的是积木顶面，越远越被推向远处（修正前远端偏远约 4 cm）。
积木顶面中心 (u,v) 的换算为：

```text
x0 = (u-320) × 0.16/640            y0 = 0.20 + (480-v) × 0.16/480
x  = cx + (x0-cx)/scale + offset_x  y  = cy + (y0-cy)/scale + offset_y
```

当前 `scale=1.22`、`(cx,cy)=(0.0035,0.131) m`，由 7 个实测位置拟合，
残差不超过 3.2 mm；数据与原图在 `artifacts/task17/parallax-fit-20261204/`。
贴住侧边（|x|>5.5 cm）的积木会被算得偏向中线约 3.6 mm，`edge_start_m=0.055`、
`edge_gain=0.38` 只把这一段向外推，以积木与板面的接触角为准核对后误差 ≤ 0.3 mm。
检测框贴住图像边缘时用未截断的边推算中心，两侧都截断的目标跳过。
换观察位、`dp.bin` 或积木尺寸后须重新采点拟合；观察位与
`parallax.json` 不一致时程序拒绝启动。

十字以远约 5 cm 外（积木中心 `y` 约 0.332 m 以远），积木顶面越过标定框远边，
在透视校正图中被裁掉，视觉识别不到；逆解本身可达约 0.341 m。
标定框内其余位置（含近边、两侧边和四角）逆解均有效，见测试与验证记录。
程序仍逐目标检查逆解，跳过无解或超出舵机范围的目标。

默认模型直接读取
`/home/fourth180_atlas_om_20261030/output/fourth180_bs1.om`；
输入 FP16 RGB NCHW [1,3,640,640]，输出 [1,25200,9]。
模型和模型目录内参考数据不写入、不搬动。可用 `--model` 指定其他兼容模型。

### 指定颜色的单次抓取

摆好积木后，在 Atlas 上一条命令完成一次完整抓放（会让机械臂运动，手离开运动范围）：

```bash
cd /home/HwHiAiUser/RobotArm && bash scripts/sort_task17.sh green 近左角
```

颜色为 `red`、`green`、`blue`、`yellow`；第二个参数是可选的位置备注，写进证据目录名。
脚本先确认 1、2 号舵机读回与 `XYT_config.txt` 完全一致，必要时启动逆解服务，
再做 10 帧带逆解检查的预览；指定颜色未检出或无有效逆解时不动作并退出。
随后执行 `sort --color`，只抓该颜色中置信度最高且可达的一块，放入对应颜色桶后回观察位。
预览、分拣日志和图像保存在 `artifacts/task17/sort-<时间>-<颜色>-<备注>/`。

### 单块验收

先在一个固定位置按 [单块验收文档](docs/task17-single-block-acceptance.md)
逐步执行：10 帧识别/IK 检查 → 张爪停位并确认对准 →
只闭爪 → 只抬升并确认持物 → 转桶、释放 → 回观察位。
每个动作后都停下检查读回和现场状态，任一步异常先停止后续动作。

预览命令可整行复制：

```bash
python -m dofbot_garbage_yolov5.main --mode preview --headless --check-ik --frames 10
```

张爪停位后，现场确认夹爪中心对准积木、两指夹持面与积木侧面有可见重叠，
且无碰撞，再进入闭爪步骤。
预览有解和关节读回正常都不能代替实物夹住/抬升持物的确认。

### 记录四个放置位置

先通过现有控制界面把夹爪依次移到红、绿、蓝、黄桶上方的安全释放位置，再分别运行对应命令：

    ros2 run dofbot_garbage_yolov5 main --mode record-bin --color red
    ros2 run dofbot_garbage_yolov5 main --mode record-bin --color green
    ros2 run dofbot_garbage_yolov5 main --mode record-bin --color blue
    ros2 run dofbot_garbage_yolov5 main --mode record-bin --color yellow

每次命令都会提示确认当前位置，按回车后只读取 1–5 号舵机角度并保存。
程序不会移动机械臂、切换舵机扭矩或调用 Arm_Button_Mode。
读取失败时不会改动已有配置。已有角度也可通过 --joints J1 J2 J3 J4 J5 直接录入；
此方式无需连接机械臂。6 号夹爪由分拣程序控制，松开 20°、夹紧 133°。

### 实际分拣

先完成单块分步验收及目标位置复核。四个桶位记录完整、机械臂回到标定观察位后，
保持逆解服务运行，才执行：

```bash
ros2 run dofbot_garbage_yolov5 main --mode sort --headless --frames 5
```

`--frames 5` 仍会触发实体抓取，
不能用它替代张爪停位和分步确认。各目标位置的实物验收完成后，去掉
`--frames 5` 可持续分拣。

此模式会发送实体动作。缺少任意桶位时直接退出。
每 5 帧按置信度依次检查全部候选，抓取其中一个有有效逆解的目标；
不可达的高置信度目标不会阻塞其他同色候选。预览坐标仍显示每色的最高置信度目标。
顺序为：观察位抬臂 → 转向抓取点 → 下降并夹紧 → 抬臂 → 转向对应桶位
→ 下降并松爪 → 抬臂 → 回观察位。每次抓取后重新打开相机，丢弃旧画面。

启动时读取六个舵机；全部读回与观察位及张爪角相差不超过 1° 时，
保留当前位置，避免重复归位改变已确认的相机视角。读回缺失时停止。
每步动作完成后检查六个读回，容差为 5°；未通过时重发一次，
再次未通过则报错停止，保持当时姿态，不自动恢复观察位。

Ctrl+C 停止程序；当前运动需等待舵机执行结束。动作写入和关节读回
均不能证明是否夹住物体，命令测试和数学可达仍须配合实物抓放验证。

### 软件验证与开发流程

```bash
source ros2_dofbot_ws/setenv.sh
PYTHONPATH=ros2_dofbot_ws/src/dofbot_garbage_yolov5 python -m unittest discover -s ros2_dofbot_ws/src/dofbot_garbage_yolov5/test -v
python -m compileall -q ros2_dofbot_ws/src/dofbot_garbage_yolov5 scripts
for script in ros2_dofbot_ws/setenv.sh scripts/*.sh; do
  bash -n "$script" || exit
done
```

测试覆盖已确认的两个接口边界：视觉输入到颜色/像素框/基座坐标，
以及抓取请求到机械臂公开指令序列。测试替身不访问舵机。
视差测试用 7 个实测位置要求修正后误差 ≤ 4 mm，贴住侧边的 2 个位置 x 误差 ≤ 1.5 mm。
当前共 43 项测试，其中 7 项真实 IK/FK 服务测试默认跳过。它们按积木中心覆盖
近边（y=0.2145 m）、两侧边（x=±0.0655 m）、四角和远端识别边界（y=0.332 m），
要求全部有有效逆解且夹取中心误差 ≤ 3 mm；近半区须在手指根部夹取、2–4 号舵机
离限位 ≥ 10°；底座转动后两指与框边偏差 ≤ 2°；远边 y=0.3455 m 无解；
另检查 `tar_z` 低于 0.2 m 时被忽略，以及非法输入拒绝。
在 Atlas 运行 `bash scripts/validate_task17.sh HEAD`，从指定已提交快照
构建三个包并执行完整测试，要求全部通过、零跳过。
Atlas 的 NPU、相机和实物抓放另做设备验收。

采用 TBD：短期分支 → 小 PR → CI 通过 → 及时合入 main。
GitHub Actions 检查面向 main 的 PR 及 main push；设备验证流程见
[docs/ci.md](docs/ci.md)，历史记录见
[docs/task17-validation.md](docs/task17-validation.md)。发布 tag 从已验证主干创建。
