# 任务 17：单块积木验收测试

本文档用于在 `robotic-arm` 上验收一块积木的完整分拣闭环。验收对象是：

`识别正确 -> 坐标/逆解有效 -> 夹爪对准 -> 闭爪夹住 -> 抬升仍持有 -> 放入对应桶 -> 回观察位`

每次只放一块积木。第一次建议使用黄色积木，因为黄色已经有一轮成功记录；红、绿、蓝需要分别重复本流程。

## 1. 通过标准

一块积木只有同时满足以下条件才算通过：

1. 预览至少 10 帧都识别到正确颜色，目标坐标稳定，真实 IK 每帧都有有效结果。
2. 抓取位夹爪两指位于积木两侧，中心对准，夹持面与积木侧面有可见重叠，且无碰撞。
3. 闭爪后，现场确认积木被夹住；夹爪角度读回约为闭合角度。
4. 只抬升、不转底座时，现场确认积木仍随夹爪抬起。
5. 到对应颜色桶后松爪，现场确认积木落入桶内。
6. 机械臂回到观察位，读回角度在目标值约 5 度内。
7. 回观察位后重新预览 10 帧，原标定框内不再检测到这块积木。

任一步失败都记录为“不通过”，先恢复安全姿态，再处理异常；不要直接重复完整分拣。

## 2. 安全和现场准备

- 通过 SSH 连接设备：`ssh root@robotic-arm`。密码不要写入脚本或文档。
- 工作目录固定为 `/home/HwHiAiUser/RoboticArmPrototype`。
- 桌面、底座和地图保持标定时的位置不动。
- 标定框内只放一块积木，其他积木移出相机视野；四色桶保持原位置。
- 人手离开机械臂运动范围；抓取、抬升、转向和落桶时不要扶机械臂。
- 任何读回为空、动作异常、碰撞或积木掉落，都立即停止后续动作。

远程终端先加载环境：

```bash
cd /home/HwHiAiUser/RoboticArmPrototype
source ros2_dofbot_ws/setenv.sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
```

## 3. 检查当前配置

先确认机械臂停在标定观察位：读回的 1、2 号舵机必须与 `XYT_config.txt` 的 `x`、`y` 完全相同，
例如 `[86, 129, 0, 0, 90]`。程序判断“已在观察位”时允许 ±1°，但 1 号舵机差 1° 会让目标坐标偏约 4–5 mm。
读回不一致时，先用控制界面把 1 号舵机转到偏 2° 的角度，再转回标定值，然后重新读回确认。

```bash
python -c 'import time; from Arm_Lib import Arm_Device; a = Arm_Device(); print([a.Arm_serial_servo_read(i) for i in range(1, 7)])'
```

再记录本次验收使用的配置，不要凭记忆填写：

```bash
cat Camera_Cal/config/XYT_config.txt
python -c 'import numpy as np; print(np.fromfile("Camera_Cal/config/dp.bin", dtype=np.int32).reshape(4, 2).tolist())'
cat ros2_dofbot_ws/src/dofbot_garbage_yolov5/config/board.json
cat ros2_dofbot_ws/src/dofbot_garbage_yolov5/config/offset.txt
cat ros2_dofbot_ws/src/dofbot_garbage_yolov5/config/parallax.json
cat ros2_dofbot_ws/src/dofbot_garbage_yolov5/config/bin_poses.json
```

当前已确认的基准约定如下：

- 标定框宽、深均为 `0.16 m`；近边到一号舵机转轴中心为 `0.20 m`。
- 观察位由 `XYT_config.txt` 的 `x/y` 决定，姿态为 `[x, y, 0, 0, 90]`；不要手写旧的 `[83,133]` 或其他历史角度。
- 当前换算先求积木顶面在板面的位置，再做视差修正，最后加偏移：

  ```text
  x0 = (u - 320) * width_m / 640
  y0 = near_edge_y_m + (480 - v) * depth_m / 480
  x1 = cx + (x0 - cx) / scale
  x1 += sign(x1) * edge_gain * (|x1| - edge_start_m)   # 仅当 |x1| > edge_start_m
  x  = x1 + offset_x
  y  = cy + (y0 - cy) / scale + offset_y
  ```

  `(u, v)` 是积木顶面中心：检测框贴住图像边缘时，用未截断的边加半个 `top_face_px` 推算；两侧都截断的检测框跳过。`scale`、`(cx, cy)`、边缘项 `edge_start_m`、`edge_gain` 来自 `parallax.json`，只对其中记录的观察位有效，观察位不一致时程序拒绝启动。边缘项只作用于左右边缘附近：贴住侧边的积木，若不修正会被算得偏向中线约 3.6 mm。
  校正图左侧是较小的基座 `x`，右侧是较大的基座 `x`；图像上方是较大的 `y`，即更远离底座。
- `offset.txt` 的两个数依次是 `offset_x`、`offset_y`，单位米。视差修正后基准值为 `0.0066`、`0.0040`（#9 两个示教抓取位反推）；不要继续使用历史的 `0.016`、`0.01` 或 `-0.071`。
- `bin_poses.json` 中的桶位是五个机械臂关节角，不包含六号夹爪角。
- `preview --check-ik` 和 `sort` 均调用普通 `ik`，请求 `tar_z=0.0`。服务端把积木中心上方 20 mm 当作夹取中心：近处按 0.10 m 工具长度在手指根部夹取，远端依次放宽到 0.11、0.12 m（靠近指尖）。课程 Roll 无有效逆解时，在 -160°～-90° 间按 5° 换姿态；Yaw 跟随底座方向，5 号舵机另行计算使两指与标定框的边平行；FK 复核腕部和夹取中心误差均 ≤ 2 mm。

如果这些文件在验收前被改动，先把改动记录在验收表中，不要直接开始实体动作。

## 4. 启动逆解服务和无动作预览

终端 A 启动一次逆解服务并保持运行：

```bash
ros2 run dofbot_moveit dofbot_server
```

终端 B 执行 10 帧预览。该命令不发送机械臂动作：

```bash
cd /home/HwHiAiUser/RoboticArmPrototype
source ros2_dofbot_ws/setenv.sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m dofbot_garbage_yolov5.main \
  --mode preview --headless --check-ik --frames 10
```

逐行检查输出 JSON：

- `detections` 中只有当前积木的颜色；置信度应稳定，不能一会儿变成另一种颜色。
- `targets_m` 的坐标在标定框内并且相邻帧变化很小。
- `ik` 中该颜色必须有 `joints`，不能出现 `no usable IK solution`。
- 记录第 10 帧的 `bbox_px`、`targets_m` 和 `joints`。

预览失败时不要进入实体动作：

| 现象 | 先检查 | 可修改参数 |
| --- | --- | --- |
| 无检测 | 相机、镜头遮挡、积木是否在框内；重新打开相机让它丢弃预热帧 | `XYT_config.txt` 的 `thresh` 仅在二值标定重新测量后修改 |
| 颜色跳变 | 光照、积木是否被遮挡、模型文件是否正确 | 先调整现场光照；不要用 `offset.txt` 修颜色 |
| 无检测（远端） | 十字以远约 5 cm 外，积木顶面越过标定框远边，被透视校正裁掉，无法识别 | 把积木移回十字以远 5 cm 以内 |
| 逆解无效 | 只应出现在十字以远约 6 cm 外（积木中心 `y` 约 0.341 m） | 先移动积木；只有实测尺寸变化时才改 `board.json` |
| 所有目标都固定偏一侧 | 先确认横轴公式没有被改回；再做停位测量 | `offset.txt` 一次只改一个轴，见第 7 节 |

## 5. 分步动作验收

正式验收不直接运行连续 `sort`。下面的命令每次只发送一组关节角，等待动作完成后读取六个舵机并打印 JSON；看到输出和现场状态都正常，才执行下一条命令。

### 5.0 创建单步执行工具

在远程工作区的已加载环境中执行一次：

```bash
cat >/tmp/task17_step.py <<'PY'
import json
import sys
import time

from dofbot_garbage_yolov5.arm_adapter import ArmAdapter

if len(sys.argv) != 9:
    raise SystemExit(
        "用法: task17_step.py LABEL DURATION_MS J1 J2 J3 J4 J5 GRIPPER"
    )
label = sys.argv[1]
duration_ms = int(sys.argv[2])
target = [float(value) for value in sys.argv[3:]]
if duration_ms <= 0 or len(target) != 6:
    raise SystemExit("duration_ms 必须为正数，且必须提供六个角度")

arm = ArmAdapter()
def read_pose():
    values = []
    for servo_id in range(1, 7):
        values.append(arm.read_servo(servo_id))
        time.sleep(0.12)
    return values

before = read_pose()
print(json.dumps({"label": label, "target": target, "before": before}), flush=True)
arm.move_joints(target, duration_ms)
time.sleep(duration_ms / 1000.0 + 0.35)
after = read_pose()
print(json.dumps({"label": label, "target": target, "after": after}), flush=True)
if any(value is None for value in after):
    raise SystemExit("读回为空，停止后续动作")
if any(abs(value - expected) > 5 for value, expected in zip(after, target)):
    raise SystemExit("读回偏差超过 5 度，停止后续动作")
PY
```

从当前配置提取观察位；把第 4 节预览输出中的五个 IK 角填入 `J1`--`J5`：

```bash
OBS_X=$(awk -F= '$1=="x"{print $2}' Camera_Cal/config/XYT_config.txt)
OBS_Y=$(awk -F= '$1=="y"{print $2}' Camera_Cal/config/XYT_config.txt)
J1=<preview-joint1>
J2=<preview-joint2>
J3=<preview-joint3>
J4=<preview-joint4>
J5=<preview-joint5>
COLOR=yellow
read -r BIN_J1 BIN_J2 BIN_J3 BIN_J4 BIN_J5 < <(
  python -c 'import json,sys; print(*json.load(open("ros2_dofbot_ws/src/dofbot_garbage_yolov5/config/bin_poses.json"))[sys.argv[1]])' "$COLOR"
)
```

`<preview-joint*>` 必须替换为本次预览得到的数值，不能保留尖括号，也不能使用历史日志中的角度。每条命令都会打印 `before` 和 `after`；`after` 未通过读回检查时，不得执行下一条。

每轮验收都从同一观察位按同一路径接近。`J1`--`J5` 必须来自本轮 preview 输出；不能使用历史日志或其他配置下的关节角。

### 5.1 恢复观察位

目标：`[x, y, 0, 0, 90, 20]`，其中 `x/y` 来自当前 `XYT_config.txt`。

执行：

```bash
python /tmp/task17_step.py observation 1800 "$OBS_X" "$OBS_Y" 0 0 90 20
```

观察点：

- 读回六个角度；一号、二号关节应接近当前 `x/y`，三、四号应接近 `0`，五号接近 `90`，六号接近张爪角 `20`。
- 相机能看到整个标定框；机械臂不遮挡框。

异常：

- 读回为空或动作未完成：停止，检查驱动连接和供电，不改视觉参数。
- 观察位画面与 `dp.bin` 框不重合：停止，重新做相机标定并更新 `XYT_config.txt`、`dp.bin`；不要改 `offset.txt` 代替相机标定。

### 5.2a 从观察位抬臂

只执行抬臂：

```bash
python /tmp/task17_step.py lift-before-pick 1200 "$OBS_X" 90 90 90 90 20
```

- 看 `after`：二至五号关节接近 `90`，夹爪仍张开到 `20`。
- 读回为空、超过 `5` 度或机械臂没有抬起：停止，不转底座；检查供电、舵机连接和机械干涉。

### 5.2b 抬臂后转到底座抓取角

确认 5.2a 正常后，只执行底座转向：

```bash
python /tmp/task17_step.py rotate-to-pick 1000 "$J1" 90 90 90 90 20
```

- 看 `after`：一号关节接近本轮 `J1`，二至五号仍接近 `90`，六号仍为 `20`。
- 若转向前未抬臂、转向中扫到桌面/桶位或读回异常：立即停止；恢复安全姿态后重新检查路径和目标角，不能继续下降。


### 5.3 下降到抓取位并暂停

目标为第 4 节预览得到的五个关节加张爪角：`[j1, j2, j3, j4, j5, 20]`。

只执行下降命令，然后停住：

```bash
python /tmp/task17_step.py descend-to-pick 1400 "$J1" "$J2" "$J3" "$J4" "$J5" 20
```

动作完成后必须暂停，不得自动闭爪。检查并记录：

- 夹爪两指应位于积木左右两侧，夹爪中心与积木中心重合。
- 确认两指夹持面与积木侧面有可见重叠；夹指不压积木、不碰桌面，积木未被推移。
- 夹爪没有压在积木上，也没有明显落在积木前后。
- 读回角度在目标约 5 度内。

如果夹爪没有对准，不要闭爪。记录偏差方向和距离；左右、前后偏差按第 7 节修改对应轴，然后回到 5.1 重测。

### 5.4 闭爪但不抬升

只有抓取位置对准、两指夹持面与积木侧面有可见重叠、无碰撞且关节读回正常，才允许闭爪；任一条件不满足都停止后续动作。

只发送六号舵机闭合：目标 `[j1, j2, j3, j4, j5, 133]`，等待约 `800 ms`。

执行：

```bash
python /tmp/task17_step.py close-at-pick 800 "$J1" "$J2" "$J3" "$J4" "$J5" 133
```

观察点：

- 先看六号舵机 `after` 是否接近 `133`；读回空或误差大于 `5` 度时停止。
- 再从侧面和正面确认积木被两指夹住，未被推走，且没有留在桌面；不确定就保持当前位置，不抬升、不转向。

异常时保持机械臂不动：

- 六号读回没有到 `133`：保持其他关节不动，张爪并做空载开合测试；检查六号舵机、线缆和供电，不改抓取坐标。
- 读回到 `133` 但积木未夹住：不抬升；张爪恢复，检查中心对准与两指夹持面是否接触积木侧面；XY 不合格改相应 `offset.txt` 轴。只有抓取位置正确而夹爪仍夹持不足，才在空载测试后小步改 `close_angle`。
- 积木被推走：停止并张爪；恢复积木到标记点，检查中心对准与夹爪接触位置。不要先加大闭合角或夹持力。

### 5.5 只抬升，不转底座

目标为 `[j1, 90, 90, 90, 90, 133]`。这是关键的持物检查步骤。

执行：

```bash
python /tmp/task17_step.py lift-with-block 1200 "$J1" 90 90 90 90 133
```

执行后暂停，确认 `after` 中一号接近 `J1`、二至五号接近 `90`、六号接近 `133`，再观察：

- 现场确认积木随夹爪离开桌面并仍被夹住。
- 记录六号舵机读回；没有夹持力/电流反馈时，现场观察是必要条件。

如果积木没有离桌、掉落或在夹爪中滑动：停止，不得转桶；安全放下积木并检查 `close_angle`、抓取对准情况和抬升速度，一次只改一项，再从单块步骤复测。

### 5.6 转到对应颜色桶上方

以红、绿、蓝、黄对应的 `bin_poses.json` 五关节为准，先转到 `[bin_j1,90,90,90,90,133]`，保持闭爪。

执行：

```bash
python /tmp/task17_step.py rotate-to-bin 1000 "$BIN_J1" 90 90 90 90 133
```

观察点：

- 转向前先确认机械臂已抬高。
- 转向过程中积木仍在夹爪中。
- 读回一号舵机接近桶位角，其他关节保持抬起。

如果桶位不安全或积木掉落，停止；修复桶位只改 `bin_poses.json` 对应颜色，不改抓取偏移。

### 5.7 下降、松爪并确认落桶

#### 5.7a 下降到桶位

```bash
python /tmp/task17_step.py descend-to-bin 1400 "$BIN_J1" "$BIN_J2" "$BIN_J3" "$BIN_J4" "$BIN_J5" 133
```

检查 `after` 读回在 `5` 度内，现场确认夹爪位于桶内且积木仍被夹住。位置不对或接触桶沿时停止，不松爪；只修对应颜色在 `bin_poses.json` 中的五关节角。

#### 5.7b 在桶内松爪

确认 5.7a 通过后，只松开夹爪：

```bash
python /tmp/task17_step.py release-in-bin 800 "$BIN_J1" "$BIN_J2" "$BIN_J3" "$BIN_J4" "$BIN_J5" 20
```

检查六号读回接近 `20`，现场确认积木落入对应桶且未卡在桶沿/夹爪。若未释放，保持位置检查张爪角和六号舵机，不移动底座。

#### 5.7c 桶内抬爪

确认积木已落桶后，再抬臂：

```bash
python /tmp/task17_step.py lift-from-bin 1000 "$BIN_J1" 90 90 90 90 20
```

检查读回和现场状态正常后，才允许继续回观察位。

### 5.8 回观察位

#### 5.8a 先沿当前底座方向抬臂

抓取点抬臂目标：

```bash
python /tmp/task17_step.py lift-for-return 1000 "$J1" 90 90 90 90 20
```

桶位释放后则把 `J1` 换成 `BIN_J1`，夹爪保持张开 `20`。检查二至五号关节接近 `90`、六号接近 `20`；未抬高或读回异常时停止，不旋转底座。

#### 5.8b 抬高后转回观察位方向

```bash
python /tmp/task17_step.py rotate-to-observation 1000 "$OBS_X" 90 90 90 90 20
```

检查读回：一号接近 `OBS_X`，二至五号接近 `90`，六号接近 `20`。异常时停止，不下降。

#### 5.8c 下降到观察位

确认 5.8b 通过后执行：

```bash
python /tmp/task17_step.py return-to-observation 1400 "$OBS_X" "$OBS_Y" 0 0 90 20
```

检查所有读回在目标 `5` 度内、相机能看到整个标定框，再执行第 4 节无动作预览 10 帧，确认原积木已离开标定框。若观察位/画面偏离，按 7.3 处理相机标定。

## 6. 单块最终判定

填写以下记录，不能只写“动作执行完成”：

| 项目 | 记录 |
| --- | --- |
| 日期/操作者 |  |
| 颜色 |  |
| 预览帧数、颜色是否稳定 |  |
| 目标像素中心/目标米坐标 |  |
| IK 五关节角 |  |
| 抓取位现场是否对准 |  |
| 闭爪读回角度 |  |
| 抬升后是否仍持有 |  |
| 桶位五关节角 |  |
| 是否落入正确桶 |  |
| 回观察位读回 |  |
| 回位后 10 帧是否无目标 |  |
| 结论 | 通过 / 不通过 |

## 7. 参数修复规则

一次异常只改一个变量，改动前保存原文件和现场照片。

### 7.1 横向偏差

在 5.3 张爪停位测量：

- 夹爪在积木**画面右侧**：减小 `offset_x`，例如每次减 `0.005 m`，重新走 5.1--5.3。
- 夹爪在积木**画面左侧**：增大 `offset_x`，例如每次加 `0.005 m`。

不要再次把公式改成 `(320-u)`；当前代码和文档约定是 `(u-320)`。

### 7.2 前后偏差

- 夹爪比积木更远离底座：减小 `offset_y`。
- 夹爪比积木更靠近底座：增大 `offset_y`。

同样每次只改 `0.005 m` 左右；每次修改后都重新停在张爪抓取位测量。若不同位置需要完全不同的偏移，说明全局 `offset.txt` 不足，应重新测量 `board.json` 或建立多点坐标标定，不要继续累加偏移。

### 7.3 相机标定偏差

- 黑框或中心十字在透视图中错位：重新生成 `dp.bin`，并将新观察位角度和阈值写入 `XYT_config.txt`。
- 透视框正确但目标坐标随位置产生非线性误差：检查框宽深、近边距离和桌面是否移动，修改 `board.json` 前重新实测。
- 标定后底座或地图移动：整套 XYT、`dp.bin`、`board.json`、`offset.txt` 都视为失效，重新标定。

### 7.4 夹爪参数

当前 `GarbageGraspMove` 的默认张爪/闭爪角为 `20/133`，闭合等待约 `800 ms`。`close_angle` 是 `garbage_grap.py` 中的构造参数；调整前先做空载开合并读回：

- 六号舵机不到目标角：检查硬件和供电，不能靠改坐标修复。
- 到目标角但夹不住：在确认抓取位置正确后，小步调整闭爪角或闭合时长；每次调整后必须重新做 5.3--5.5。
- 夹爪把积木推走：优先检查中心对准与夹爪接触位置，不能直接增加闭合力度。

### 7.5 桶位参数

桶位只改 `bin_poses.json` 中对应颜色的五个关节。记录新角度前，先空载走到桶上方确认安全；不要用桶位角度修复抓取位置。

## 8. 停止条件

出现以下任一情况立即停止后续动作，并把机械臂抬到安全位或保持当前安全姿态：

- IK 无解、读回为空、舵机误差超过约 5 度。
- 机械臂碰撞桌面、桶边或积木明显被推飞。
- 闭爪后无法确认积木是否夹住。
- 积木在抬升或转向中掉落。
- 颜色不确定、目标超出标定框或远边位置不可达。

停止后先保留日志、配置快照和照片，再决定只调整哪一个参数。

## 9. 验收后再做的测试

单个黄色积木通过后，按完全相同的分步流程分别测试红、绿、蓝。每种颜色至少成功一次，再测试近侧和中部的左、中、右位置。不要先运行持续分拣模式；连续模式只能作为单块分步验收全部通过后的回归测试。
