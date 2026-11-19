# 项目整合与运行

本地整合分支为 `codex/project-integration`。本轮接通 Vue、FastAPI、SQLite、批次协调、扫描、定位与动作边界。软件闭环可以在没有 ROS 和机械臂的电脑运行；Atlas、真实模型、相机和实体分拣仍需按后文分层核验。动作回执 `completed` 仅表示序列结束，不证明正确投放。

## 来源和目录

| 部分 | 固定来源 |
| --- | --- |
| 应用及动作协议、离线视觉资产 | `f5f23878b81d03131a087c92184005b9b3b67622` |
| Scan、图像归档、定位配置 | `3fc97bd5ce204361da3119b0d4ec496f4975b8a2` |
| FastAPI、会话、SQLite | `9f2165d1645d7faf0d4043cb05be47f54ffcad58` |
| Vue 页面 | `0ef4a4fc20e09d86a9a1ff3e76f97cfe162ba7e6` |
| 本地定位、IK、示教抓放 | `Robotic-Arm-Prototype-main.zip`，SHA256 `5a7587eba9f95339747db1eeaa13246971a4dc155068ae5958411114cc4d7028` |
| 观察位标定及六路回读更新 | `Robotic-Arm-Prototype-0.1.1.tar.gz`，SHA256 `625e1fe3f65607cee5841b2b69d38dc9450138331b2aed4c7aee8a32ffcdeefc` |

正式包位于 `remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/`：`dofbot_info` 保存生成接口，`dofbot_sorting` 保存应用，`dofbot_moveit` 保存数学服务和 AArch64 原生资源。`vision/` 保存离线训练及推理资产。未使用 main 作为整合来源。

应用新增入口如下：

| 入口 | 职责与运行边界 |
| --- | --- |
| `sorting_software` / `python -m dofbot_sorting.software_runtime` | 无 ROS 的真实 HTTP、SQLite、协调器和网页；设备输入与输出均为替身 |
| `sorting_coordinator` | 唯一运行数据库写入进程；真实 Scan/Motion 客户端及设备探针 |
| `sorting_vision` | 独占相机、透视校正、OM 推理、归档；不接触舵机 |
| `sorting_motion` | Action 执行器，默认 dry-run；真实驱动需显式 real 与已核验配置 |
| `sorting_backend serve` | 只读查询数据库，通过 ROS 转发控制；不直接调 Scan/Motion |

## 在电脑运行完整软件闭环

以下从仓库根目录执行。前端固定 Node 22.16.0、npm 10.9.2，Python 软件整合验证使用 3.12.14。不需要 ROS 或 Conda，不导入 Arm_Lib。

先构建页面：

```powershell
$web = 'remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web'
Push-Location $web
npm ci
npm test
npm run build
Pop-Location
```

没有对应 Node 版本时，可在前端目录使用 `npx --yes --package node@22.16.0 --package npm@10.9.2 -c "npm ci"`，测试及构建同样替换最后的 npm 命令。不安装全局依赖。

Windows PowerShell：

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

如果 `.venv` 已存在，应先核对其解释器和用途，复用合适环境或选定新的环境路径，不覆盖原环境。Linux 上使用独立环境：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-integration-test.txt
export PYTHONPATH="$PWD/remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting"
.venv/bin/python -m dofbot_sorting.software_runtime \
  --run-dir "$PWD/artifacts/software-$(date +%Y%m%d-%H%M%S)" \
  --vision-config "$PYTHONPATH/config/vision.synthetic.json" \
  --static-root "$PYTHONPATH/web/dist" --port 8765
```

打开 `http://127.0.0.1:8765/`，先申请控制权，再选择颜色并启动。初始页面只读；另一个标签页不能接管已有控制权。停止按钮等待已受理动作结束，并禁止新目标。图像和历史由真实后端读取临时库及归档。

`--run-dir` 必须不存在，入口只创建新库，不复用、迁移或清空已有数据库。每次运行选新目录。退出用 Ctrl+C，保留证据目录。可在新目录附加 `--scenario missing`、`ambiguous`、`capture-error` 或 `unknown` 检查失败路径；`--delay` 是替身调用延迟，不是实机运动时间。

替身使用虚构像素、预测、逆解和回显关节，真实调用扫描预后处理、PNG 归档、平面定位和本地动作策略。它不是真实物理仿真，不证明识别精度、机械可达性或正确投放。`?demo=1` 则是完全独立的浏览器演示，不访问上述后端。

## 协调和请求规则

每次启动预先保存稳定目标编号。每件依次观察、生成新扫描编号、归档、核对模型及配置摘要、定位、保存 sending，然后调用 Motion。每次抓放后重新观察和拍照。首次缺失、低分、同色歧义或局部定位失败，进行一次专门复查后跳过；全局故障或动作不明进入 needs_review。

控制请求保留完整 `request_id`。响应丢失后先查询原编号，未找到才用原始内容调用 resolve，阻止迟到受理，不重发启动。正常请求仍在传输时不提前收敛。心跳由实际控制页发出，空闲控制页也续租；查询本身不续租。无 Web Locks 的普通 HTTP 页面采用独立页面身份并显式申请控制权，待核对页面保持只读。

停止、失联及迟到扫描不能触发下一件动作。重启撤销旧租约，未决发送归 unknown，不重放。存储失败锁定协调器，保留故障信息。真实动作客户端发生 unknown 后需要检查并重启，不能仅关闭网页异常记录来清除客户端门禁。

## 当前现场配置要求

`config/local-source.json` 仅为 `source_snapshot`，记录压缩包历史参数，不能作为真实启动配置。不得将它改个 kind 就称为已标定。

现场视觉配置按 `config/vision.synthetic.json` 的结构，重新测量并记录设备、相机、角点、原图/校正空间、观察姿态、毫米工作区、物理平面 Z、适用条件及新版本。真实入口还要求 `kind:"measured"`、`verified:true`、非空 `placement_instructions`。格式详见应用 [VISION.md](../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/VISION.md)。

动作配置是 JSON，顶层包含以下字段：

| 字段 | 内容 |
| --- | --- |
| `kind` / `verified` | 实测配置为 measured / true；synthetic 只能 dry-run |
| `vision_config_sha256` | 同一次部署视觉 JSON 原始字节的 SHA256 |
| `model_version` | OM 原始字节的 `sha256:` 加 64 位十六进制摘要 |
| `motion.observation_joints_deg` | 五个关节的观察位，度 |
| `motion.bin_joints_deg` | harmful/kitchen/recyclable/other 的五关节示教姿态 |
| `motion.joint_limits_deg` | 五组实测下限、上限，度 |
| `motion.observation_tolerance_deg` | 扫描前六路回读容差，度，最大采用 1° |
| `motion.stage_tolerance_deg` | 可选，其他运动阶段的六路回读容差，度。省略时沿用原配置中的 `observation_tolerance_deg`。0.1.1 原型采用 5°，现场配置以实测为准。 |
| `motion.gripper_open_deg` / `gripper_closed_deg` | 已核验的开闭角度 |
| `motion.orientation_rpy_rad` | 三个求解姿态参数，弧度 |
| `motion.workspace_mm` | xmin/xmax/ymin/ymax，必须与视觉配置相同 |
| `motion.plane_z_mm` / `plane_tolerance_mm` | 基座物理平面高度及允许误差，毫米 |

观察姿态、平面、工作区和视觉摘要必须对应。观察请求先核对五个关节及夹爪。已经到位时直接允许采集新帧，需要归位时走两步并按观察容差核对终点。普通 IK 的 `tar_z=0` 选择平面求解模式，公共坐标保留实测平面高度。每次抓放只逆解一次，再执行十一步关节序列。指令时长合计 11.4 秒，每步增加 0.2 秒等待，六路读回另有每路 0.12 秒等待。需要在 Atlas 上测量完整请求时长，再设置观察、抓放和扫描超时。任何读回异常都会停止后续阶段并进入人工核查。

## Atlas 上不发送实体运动的下一层验证

当前未在 Atlas 执行。先核验主机身份、ARM64、Python/ROS Humble、依赖、相机、OM 和 native `.so`。`dofbot_moveit` 的原生库仅支持 AArch64，不能在 Windows 或 x86_64 用替身结果代替数学回归。以下命令以代码已处于仓库根目录、依赖已核验安装为前提：

```bash
source /opt/ros/humble/setup.bash
cd remote-robotic-arm/RobotArm/ros2_dofbot_ws
colcon build --symlink-install --packages-select dofbot_info dofbot_sorting dofbot_moveit
source install/setup.bash
colcon test --packages-select dofbot_info dofbot_sorting
colcon test-result --verbose
ros2 run dofbot_sorting sorting_smoke
```

完整三个包的构建不等于既有 CI 只构建 info/sorting 的门禁。数学服务只做运算；在独立已加载环境的终端运行：

```bash
ros2 run dofbot_moveit dofbot_server --ros-args -r trial_service:=/kinematics
```

下一组命令需要事先设置并核对 `VISION_CONFIG`、`MOTION_CONFIG`、`OM_MODEL`、`IMAGE_ROOT`、`DATABASE`，均为绝对路径；数据库必须是已明确创建并检查过的新候选库。还需根据实测设置 `SCAN_TIMEOUT`、`MOTION_TIMEOUT`、`PROBE_TIMEOUT`、`ADOPTION_THRESHOLD`。仓库当前没有可直接用于实体的现场配置。

每条在独立终端运行，并加载同一工作区：

```bash
: "${VISION_CONFIG:?set verified vision JSON}" "${MOTION_CONFIG:?set matching motion JSON}"
: "${OM_MODEL:?set checked OM}" "${IMAGE_ROOT:?set shared image root}"
ros2 run dofbot_sorting sorting_vision --config "$VISION_CONFIG" \
  --model "$OM_MODEL" --image-root "$IMAGE_ROOT" --camera 0
```

```bash
: "${MOTION_CONFIG:?set matching motion JSON}"
ros2 run dofbot_sorting sorting_motion --config "$MOTION_CONFIG" --mode dry-run
```

```bash
: "${DATABASE:?set candidate DB}" "${IMAGE_ROOT:?set shared image root}"
: "${VISION_CONFIG:?set verified vision JSON}" "${MOTION_CONFIG:?set matching motion JSON}"
: "${SCAN_TIMEOUT:?set measured seconds}" "${MOTION_TIMEOUT:?set measured seconds}"
: "${PROBE_TIMEOUT:?set measured seconds}" "${ADOPTION_THRESHOLD:?set selected score threshold}"
ros2 run dofbot_sorting sorting_coordinator --database "$DATABASE" --image-root "$IMAGE_ROOT" \
  --vision-config "$VISION_CONFIG" --motion-config "$MOTION_CONFIG" --mode dry-run \
  --scan-timeout "$SCAN_TIMEOUT" --motion-timeout "$MOTION_TIMEOUT" \
  --probe-timeout "$PROBE_TIMEOUT" --adoption-threshold "$ADOPTION_THRESHOLD"
```

dry-run 的关节回显不能证明实体已在观察位。真实相机扫描前仍须现场确认实际固定姿态与标定一致；启动探针会拍照和推理，但不发送运动。探针核对节点配置摘要与模式，存储探针目前仅检查可读数据库和归档目录可创建，不能保证下一次磁盘写入成功；实际写入失败会阻断运行。

Web 端按 [backend-api.md](backend-api.md) 设置同源地址、页面签名环境和静态目录，使用一个 worker。后端 `--ros-timeout` 应覆盖两个设备探针的调用预算及传输开销；默认 3 秒尚未在 Atlas 测量，不能直接当作充分预算。不同时运行 `sorting_substitute`、原型 sort 或旧独立 `sorting_backend coordinator`。后者只提供未就绪控制接口，会与完整协调器争用写锁。

`--mode real` 将加载 Arm_Lib，之后收到观察/抓放请求会移动实体。该路径本轮没有执行授权与验证结果，不作为以上无运动检查的一部分。真实动作须完成现场确认后按低速单步、空载、单件、多位置、三批十二件顺序另行执行。

## 回归、证据和回退

```bash
python -m unittest discover -s remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/test -v
python scripts/ci/fast_checks.py
```

前一条需要 `requirements-integration-test.txt`；ROS 测试在缺失环境时明确 skip。既有 `tests/vision` 使用 pytest，依赖以离线视觉说明为准。前端目录运行 `npm test`、`npm run typecheck`、`npm run build`。

浏览器真实软件检查：先启动上述 normal 软件服务，在证据目录或前端目录运行 Playwright CLI，打开页面后调用 `web/scripts/verify-integration.js`。脚本只用于替身运行目录，会向真实后端提交一次启动并故意丢弃它的响应，然后核对原请求、图像和历史；不伪造服务端响应。它不适用于真实设备。

```bash
npx --yes --package @playwright/cli playwright-cli -s=integration open http://127.0.0.1:8765/
npx --yes --package @playwright/cli playwright-cli -s=integration run-code --filename=remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/scripts/verify-integration.js
```

本地证据和未测项目见 [2026-11-13 整合验证](test-records/2026-11-13-project-integration.md)。退出软件服务即可停止本地运行，保留临时库、图片和日志；源码保留在整合工作树。不执行删除、清库、reset 或推送。恢复旧部署前必须先确认无活动批次和设备状态，不能把源码回退当作设备复位。
