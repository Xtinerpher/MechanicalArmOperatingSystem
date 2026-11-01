# 视觉扫描接口契约与第四轮模型接入

日期：2026-11-01。审查基线：`feat/7-known-coordinate-pick-and-place`，完整提交 `ecaf9ddc4da7d9ca29ab66bc6d6721149ed54324`；当时 `main` 为 `be0257b296a7034f8c86b199dfd4ab0be3a7553a`。本文记录已有接口、用户已确认的图像空间，以及为接入补充的规则；不是视觉 ROS 节点已实现或团队联调已通过的证明。

## 1. 目标、依据与边界

第四轮 YOLOv5s v7.0 已完成训练、导出和 CANN 6.2.RC1 转换，目标为 Ascend310B1。用户反馈在实际设备测试效果良好。当前独立脚本尚未提供仓库的 ROS 扫描服务，本阶段先确定其接入契约。

优先级为当前仓库的需求、已接受 ADR、生成接口和实际调用路径。课程资料目录中的早期“电脑运行定位和决策”“独立 vision 包”“method 字段”不用于覆盖当前仓库约定。

- 在线模块集中在 Atlas，电脑为浏览器入口，本机 GPU 用于离线训练，依据 [ADR-0001](adr/0001-atlas-runtime-and-task-state.md)。
- 视觉实现归已有 `dofbot_sorting` Python 应用包，接口归 `dofbot_info`；不另建平行的正式 `vision` ROS 包，依据 [概要设计](概要设计.md)第 3 节。
- 协调节点确认观察姿态后请求一次扫描；视觉独占相机，不选择抓取目标、不换算基座毫米坐标、不发送机械臂动作。
- 首版每色最多一块是任务场景限制。视觉仍返回候选列表，同色多个候选不得覆盖或自行选一个，冲突由协调模块处理。

### 1.1 本次确认人员与文档状态

| 人员或角色 | 本契约中的职责 |
| --- | --- |
| 徐笑岩（用户，现负责视觉识别） | 确认识别输出、原图坐标还原、候选列表、图像保存和错误响应 |
| 徐浩然（定位与任务协调） | 确认原图配置与标定关联、候选消费、扫描请求、复查及超时处理 |
| 刘凡瑜（动作执行） | 知悉视觉与定位边界；本契约不修改其动作或驱动接口 |
| Web／记录负责人（调整后姓名待团队确认） | 确认文件引用、共享根目录与按编号读取；不默认由用户兼任 |

现有接口字段与状态来自仓库定义，相机原图坐标由用户确认。其他补充规则仍需团队审阅，不能以本文存在代替相关成员确认。徐笑岩已从 Web 调整为视觉职责；没有证据表明另一成员自动接任 Web，不据此补造调整后的分工。

本阶段对应的 Issue 只确认接口文档，建议 `needs-triage`；若使用风险标签，按文档变更使用 `risk:low`。真实扫描服务实现、验证和合入另行组织，不与本次确认混为一个已完成任务。

## 2. 已有接口及实际实现状态

以下路径均相对仓库根目录。ROS 包位于 `remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/`。

| 内容 | 证据 | 当前结论 |
| --- | --- | --- |
| 扫描请求和响应 | `dofbot_info/srv/Scan.srv` | 已有生成接口定义，直接沿用 |
| 候选结构 | `dofbot_info/msg/Detection.msg` | 已有颜色、整数框、分数及拍摄内候选编号 |
| 服务名称 | `dofbot_sorting/dofbot_sorting/ros_client.py` 的 `SortingClient.__init__` 和 `scan` | 默认命名空间 `sorting`，请求 `scan`，即 `/sorting/scan` |
| 服务端替身 | `dofbot_sorting/dofbot_sorting/ros_substitute.py` 的 `scan` | 返回固定红色候选和 `substitute://` 引用，不是真实取像推理或图像保存 |
| 替身通信测试 | `dofbot_sorting/test/test_ros_runtime.py` 的 `test_scan_and_kinematics_services_return_generated_contracts` | 覆盖现有扫描字段和请求关联，不证明真实 OM 或相机可用 |
| 正式应用入口 | `dofbot_sorting/setup.py` | 有替身、smoke、动作入口，尚无正式视觉扫描入口 |
| 数据和状态语义 | `docs/需求报告.md`第六节、`docs/specs/最小完整演示.md` | 明确候选列表、四种扫描状态、图像文件引用和协调模块唯一写库 |

最新分支已增加已知坐标动作执行代码；其 Atlas 记录明确区分软件检查、尚存的生命周期测试失败和未完成实物验收。不能把动作代码或测试记录存在理解为视觉、定位、批次与 Web 已全部实现。

### 2.1 Service：保持现有字段和类型

服务：`/sorting/scan`。类型：`dofbot_info/srv/Scan`。

| 方向 | 字段 | 现有 ROS 类型 | 必须遵守的含义 |
| --- | --- | --- | --- |
| 请求 | `batch_id` | `string` | 协调模块提供的批次编号 |
| 请求 | `scan_id` | `string` | 协调模块生成的唯一拍摄编号；视觉原样回传 |
| 响应 | `scan_id` | `string` | 与请求一致，不使用独立脚本自行生成的编号 |
| 响应 | `status` | `string` | 仅使用 `OK`、`CAPTURE_ERROR`、`INFERENCE_ERROR`、`IMAGE_SAVE_ERROR` |
| 响应 | `detections` | `Detection[]` | 同一次拍摄的零个或多个候选 |
| 响应 | `image_space` | `string` | 框和标注图使用的图像空间标识 |
| 响应 | `model_version` | `string` | 实际加载的 OM 版本，可追溯文件摘要 |
| 响应 | `original_image_ref` | `string` | 原图引用；正常结果必填，故障时保留已经成功保存的引用 |
| 响应 | `annotated_image_ref` | `string` | 标注图引用；正常结果必填，故障时保留已经成功保存的引用 |
| 响应 | `reason` | `string` | 非 `OK` 时必须有可读原因；`OK` 时为空 |

### 2.2 Detection：保持现有字段和类型

| 字段 | 现有 ROS 类型 | 含义 |
| --- | --- | --- |
| `detection_id` | `string` | 本次拍摄内唯一的候选编号，不是跨帧跟踪号或预期目标编号 |
| `color` | `string` | `red`、`green`、`blue`、`yellow` |
| `bbox_px` | `int64[4]` | `[left, top, right, bottom]`，左上包含、右下不包含 |
| `score` | `float64` | 有限的 `[0,1]` YOLO 分数，沿用目标存在分数乘类别分数的后处理定义 |

不向该消息增加 `method`、垃圾类别或毫米坐标。首版只有 YOLO，模型来源由 `model_version` 表达；颜色到分类区的映射和抓取点由任务与定位模块处理。

## 3. 本次补齐的规则与理由

本节属于接入设计，尚未在本次任务中修改实现。图像使用原图坐标已由用户明确确认；其他新增规则应随视觉 Issue 由接口相关成员审阅，不能冒称所有成员已经确认。

### 3.1 图像空间：采用相机原图

用户于 2026-11-01 确认尚未标定，先采用相机原图坐标。原点在左上角，x 向右、y 向下，单位像素。框表示彩色顶面，不是完整积木外形或物理抓取点。

模型仍使用 `1×3×640×640` 输入，输入 resize 和 letterbox 是模型内部处理。输出必须逆变换回本次原始帧的宽高后再传给定位，不能把 640×640 张量空间当成相机图像空间。标注图与原图保持相同尺寸和方向，不新增透视矫正。

`image_space` 采用 `camera_raw:<width>x<height>:<camera_profile_version>`。例如 `camera_raw:640x480:profile-v1` 仅为示例，并非已经验证的现场配置。配置版本关联相机、分辨率、旋转、镜像、裁剪和安装状态；配置清单应记录实际值。定位标定记录必须引用相同标识，不能只比较宽高。更换配置后重新校核标定。

在完成现场标定前，可以验证扫描服务和像素输出，但不能宣称可以用这些像素执行定位抓取。后续若改用透视图，必须协调修改图像空间和转换规则，不静默改变同一个标识的含义。

理由：当前独立脚本已经还原到输入原图，最少修改即可接入；没有现场标定证据时，添加透视处理无法证明定位正确。

### 3.2 浮点框转整数框

独立推理脚本输出浮点框，现有 `Detection.bbox_px` 明确要求整数。转换集中在 ROS 输出适配边界：

1. 完成模型输入坐标到原图坐标的还原。
2. 左、上向下取整；右、下向上取整。
3. 裁剪到 `0≤left<right≤width`、`0≤top<bottom≤height`。裁剪后零面积框不输出；非有限输出或非法推理张量按推理失败处理。
4. 标注图使用最终传出的整数框；绘图库右下端点若为包含式，绘制到 `right-1`、`bottom-1`，与接口的半开区间一致。

例如原图上的 `[100.2,80.7,200.1,180.3]` 变为 `[100,80,201,181]`。不要直接截断四个值，以免收缩右下边界，也不要把原图框再缩回模型空间。

理由：满足已有消息类型，保留浮点框覆盖范围，并使定位、裁剪和标注图看到相同边界。

### 3.3 多目标、候选编号和阈值

- 保留 NMS 后的候选列表，不按颜色转成字典，不根据预期颜色提前删除其他颜色的候选。
- `detection_id` 按本次结果列表生成，例如 `candidate-0001`、`candidate-0002`；下次拍摄可以重新编号。需要唯一关联时使用 `(scan_id, detection_id)`。
- 候选保留阈值归视觉配置，任务采用阈值归协调配置。应保留二者之间的候选，让协调能够区分低可靠性候选和没有候选。任务采用阈值不低于候选保留阈值，具体值需通过现场样本共同确定。
- 当前独立脚本采用置信度门槛 0.25、类别 NMS IoU 0.45，属于已有测试配置，不自动视为正式批次的最佳阈值。保持已有比较规则，并在配置与证据中记录实际值。
- 低置信度不是新增扫描错误；正常推理产生的候选及空列表均使用 `OK`。复查、跳过、同色冲突和批次结束由协调模块决定。

理由：符合现有候选列表契约，也与 ROS `Detection2DArray` 和 `yolo_ros` 的逐帧多目标组织方式一致。低置信度判断留给任务层，避免视觉用过滤结果替代任务结论。

### 3.4 图像文件与模型版本

视觉保存图像，协调保存数据库关联，Web 按编号查询。扫描响应和事件不携带图像二进制，也不新增图像 Topic 或 HTTP 路径。

统一配置共享的 `image_root`，返回相对于该根目录的 POSIX 文件引用，结构为：

```text
batches/<batch_id>/scans/<scan_id>/original.png
batches/<batch_id>/scans/<scan_id>/annotated.jpg
batches/<batch_id>/scans/<scan_id>/metadata.json
```

示例编号为文件名安全形式；实现必须将编号映射为受控目录名，不把任意输入当成路径。Web 从已保存扫描记录取引用，并限制读取在 `image_root` 内；引用不是用户提供的任意路径。共同根目录由部署配置确定，不在源码固定 `/home` 或个人电脑路径。`substitute://` 仅用于替身，不能作为真实服务成功响应的文件证据。

`metadata.json` 为图像旁的证据文件，记录原始宽高、采集时间及时间源、相机配置版本、预处理参数、候选保留及 NMS 阈值、实际 OM 完整 SHA256；它不增加 `Scan.srv` 字段。原图使用解码后的原始帧无损保存，标注图使用同帧和同坐标。

`model_version` 使用带完整 OM 摘要的版本字符串，例如 `fourth180-om-sha256:d69a8913322bedf31d335760cfdd3dd56ec32dbd6e913ac9c450f1a8028ac8d3`。启动时核对实际文件，不只以文件名 `best` 判断版本。模型路径为参数，权重、图片和运行文件不提交 Git。

正常空检测仍保存原图和无检测框的标注图。只有当前扫描所需文件成功保存后返回 `OK`；写图或证据文件失败返回 `IMAGE_SAVE_ERROR`，不能用先前扫描的文件补齐响应。

理由：仓库已决定 Atlas 集中部署和文件引用，因此共享文件目录比增加图像传输链路更直接。采集时间和配置元数据补充了现有 Service 没有 Header、尺寸字段的事实，避免为追溯信息改动公共消息。

### 3.5 状态、时间边界与新帧

| 结果 | `status` | 候选及引用规则 |
| --- | --- | --- |
| 取像、推理和保存完成，有候选 | `OK` | 返回全部保留候选、两类图像引用，`reason` 为空 |
| 正常完成但无保留候选 | `OK` | `detections=[]`，仍返回两类图像引用；不代表批次结束 |
| 相机打开或本次读帧失败 | `CAPTURE_ERROR` | 候选为空；不伪造原图或标注图引用；必须有原因 |
| 本次推理、输出解析或后处理失败 | `INFERENCE_ERROR` | 候选为空；保留已成功保存的本次原图引用；必须有原因 |
| 当前扫描图像或证据写入失败 | `IMAGE_SAVE_ERROR` | 保留已保存引用；不供本次定位采用，必须有原因 |

服务不可发现和调用超时属于通信层结果，不新增 `TIMEOUT` 扫描状态。现有 `SortingClient.scan` 默认 `timeout_sec=5.0`，这是当前代码值，不是经过现场确认的完整扫描预算；后续根据取像、推理、后处理与写盘耗时确定。超时后不自动重发请求，迟到结果不能触发动作。

协调侧串行请求扫描，视觉侧串行访问相机与推理会话，一次请求不混用多帧。每次请求取观察到位后的新帧，不能复用上一件抓放前的缓存图；相机缓存策略需在实际驱动上验证。专门复查使用新的 `scan_id`，由协调模块计数。

启动配置或模型加载失败时不宣称服务已就绪；不以假图、空检测或颜色阈值备援掩盖失败。视觉不自动移动机械臂以修复观察姿态。

## 4. 正常与空结果样例

以下 JSON 仅为生成 ROS 消息的可读展开，字段名和类型不变；不是新增 HTTP 或 JSON 通信协议。`profile-v1` 和框坐标均为测试示例。

请求：

```json
{"batch_id":"batch-001","scan_id":"scan-001"}
```

正常响应：

```json
{
  "scan_id": "scan-001",
  "status": "OK",
  "detections": [
    {"detection_id":"candidate-0001","color":"red","bbox_px":[100,80,201,181],"score":0.93},
    {"detection_id":"candidate-0002","color":"blue","bbox_px":[300,160,401,261],"score":0.82}
  ],
  "image_space": "camera_raw:640x480:profile-v1",
  "model_version": "fourth180-om-sha256:d69a8913322bedf31d335760cfdd3dd56ec32dbd6e913ac9c450f1a8028ac8d3",
  "original_image_ref": "batches/batch-001/scans/scan-001/original.png",
  "annotated_image_ref": "batches/batch-001/scans/scan-001/annotated.jpg",
  "reason": ""
}
```

空结果仍使用上述完整响应结构，改为 `detections=[]`，保留当前扫描的模型、空间与两类图像引用。取图失败示例：

```json
{
  "scan_id": "scan-002",
  "status": "CAPTURE_ERROR",
  "detections": [],
  "image_space": "camera_raw:640x480:profile-v1",
  "model_version": "fourth180-om-sha256:d69a8913322bedf31d335760cfdd3dd56ec32dbd6e913ac9c450f1a8028ac8d3",
  "original_image_ref": "",
  "annotated_image_ref": "",
  "reason": "Camera frame read failed"
}
```

## 5. 独立脚本到正式接口的差异

| 当前独立入口 | 正式接入要求 |
| --- | --- |
| 命令行指定图片或相机，结束后退出 | 在 `dofbot_sorting` 内提供独立视觉节点，持续提供现有扫描 Service；设备依赖在显式启动边界加载 |
| 自行生成 `scan_id` | 使用请求给定编号，原样回传 |
| `detected`／`no_target` | 映射为 `OK` 加候选列表／空列表 |
| 浮点 `bbox_px` | 在适配边界按本文转换为原图整数半开区间 |
| 无 `detection_id` | 在拍摄内生成唯一候选编号 |
| `method`、`class_id` 为内部字段 | 不强加到公共消息，模型来源写入 `model_version` |
| 静态图片路径和运行目录 | 明确 `image_space`，按批次和拍摄关联原图、标注图及元数据 |
| 错误以异常结束进程 | 区分启动失败、扫描四状态及通信层超时，不用空检测掩盖故障 |

既有离线训练和推理成果来自阶段提交 `e6275d1638ef99d0249c3e56d9b0c911b5bb3994`。`vision/`、`tests/vision/` 和 `docs/vision/` 已选择性保留到当前已有分支，未以旧根 README、AGENTS 或忽略规则覆盖团队文件。它们是离线成果，正式服务仍需按当前应用包组织接入，并单独核对依赖、测试及文档。

本次契约、Agent 规则和视觉成果统一维护在已有的 `feat/7-known-coordinate-pick-and-place` 分支，不另建分支。原视觉目录保留本机环境、数据、模型及离线工作快照；正式团队代码继续在英文团队目录维护，推送由用户手动执行。

## 6. 无运动验收及后续分工

1. 静态输入验证与当前 `Scan.srv`、`Detection.msg` 一致，正常、空结果、三类扫描失败分别符合表格；失败响应不会被定位采用。
2. 已知 resize／letterbox 张量得到预期原图框；覆盖非正方形原图、边缘裁剪、浮点取整和空结果，同色多个候选仍保留。
3. 每条响应 `scan_id` 与请求一致，候选编号仅在帧内唯一；同一次请求的框、原图、标注图和元数据可对应。
4. 使用替身相机和推理后端验证字段、写图故障和错误路径；测试导入不加载 acl、不打开相机、不连接机械臂。普通 CI 不下载模型或运行 OM。
5. 在 Humble 环境构建并测试 `dofbot_info` 和 `dofbot_sorting`；真实扫描服务替代同名替身服务时，不同时运行两个 `/sorting/scan` 提供者。
6. Atlas 上加载第四轮 OM 并调用同一个扫描服务，保存当前帧、结果与日志；改变静止场景验证取得新图。全程不启动动作节点、不调用 Motion、Arm_Lib 或课程 Notebook。

视觉负责人提供候选与图像；定位负责人基于原图配置标定，并检查 `image_space` 匹配后换算；协调负责人决定候选采用、复查、超时和迟到结果处理；Web／记录负责人按共享根目录和已保存关联读取图像。

实际相机配置版本、定位映射、任务采用阈值、完整扫描超时和共享目录的部署路径仍需相应负责人在联调配置中固定。它们不阻止当前消息结构的沿用，但未确认时不能进入真实抓取。本文本次只完成设计和静态核对，未实现新节点、构建 ROS 或执行实体动作。

## 7. 同类项目经验与方案取舍

| 方案 | 收益与代价 | 结论 |
| --- | --- | --- |
| 沿用现有 `Scan`／`Detection`，补齐边界语义 | 与现有客户端、替身和生成接口一致；需明确整数框、文件引用和空间标识 | 采用 |
| 改用 `vision_msgs` 或 `yolo_msgs` | 有通用生态类型，但框表达和元数据结构不同，需同时改客户端、测试和依赖 | 当前不采用，收益不足以抵偿兼容成本 |
| 新增 JSON Topic、HTTP 识别接口或 Action | 可独立扩展，但会增加平行接口；短扫描没有进度或取消的现有需求 | 当前不采用 |

以下来源均已实际读取，访问日期 2026-11-01：

- [ROS 2 Humble Detection2DArray](https://docs.ros.org/en/humble/p/vision_msgs/msg/Detection2DArray.html)：同帧候选数组。借鉴数组语义，保留本项目的 `.srv` 和 `.msg`。
- [ROS 2 Humble Detection2D](https://docs.ros.org/en/humble/p/vision_msgs/msg/Detection2D.html)：检测与源图要有关联，跨帧跟踪编号是独立概念。本项目按现有 `scan_id`、文件引用及元数据关联，不擅自增加 Header。
- [yolo_ros DetectionArray](https://github.com/mgonzs13/yolo_ros/blob/main/yolo_msgs/msg/DetectionArray.msg) 及 [Detection](https://github.com/mgonzs13/yolo_ros/blob/main/yolo_msgs/msg/Detection.msg)：实际 YOLO ROS 项目分离类别、分数、框和跟踪号，支持帧内多目标；不复制其三维框、分割或关键点扩展。读取的 Git blob 分别为 `064653d15083cc7dafc5786722470c02d090b0e7`、`203555ea91badc5aa44d0e6a9757175eda29017b`。
- [ROS 2 Humble CompressedImage](https://docs.ros.org/en/humble/p/sensor_msgs/msg/CompressedImage.html)：采集时间和图像坐标约定需要明确。本项目使用已有文件引用架构，借鉴元数据语义，不增加图像 Topic 或二进制服务负载。
- [ROS 2 Action 设计](https://design.ros2.org/articles/actions.html)：较长任务的反馈和取消使用 Action；现有短扫描沿用 Service，动作仍沿用既定 Motion Action。

这些依据说明补充规则的原因，不表示外部项目支持本项目的硬件、性能或已经验证我们的现场标定。
