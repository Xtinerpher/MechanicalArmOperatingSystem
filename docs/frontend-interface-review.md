# 前端接口约定与冲突核对

核对日期：2026-11-04。本文件用于前端重构前的接口对齐，不是新的 HTTP 协议，也不表示后端已实现。GitHub 最新文件优先于本地资料；未合入分支的内容单独注明。已批准的布局与当前实现见 [实施方案](specs/2026-11-05-web-console.md)，HTTP 消费格式见 [接入边界](frontend-http-adapter.md)。此处保留原核对的版本与未解决的接口缺口。

## 1. 依据与版本

| 来源 | 本次实际取得的版本 | 用途 |
| --- | --- | --- |
| GitHub `main` | `be0257b296a7034f8c86b199dfd4ab0be3a7553a` | 已合入的需求、ADR、ROS 接口及替身实现 |
| GitHub `feat/8-vision-scan-calibrated-localization` | `3fc97bd5ce204361da3119b0d4ec496f4975b8a2`，PR #23，打开且为草稿 | 最新视觉实现及其图像资源边界；尚未合入 |
| GitHub `feat/7-known-coordinate-pick-and-place` | `f5f23878b81d03131a087c92184005b9b3b67622`，PR #18，打开且为草稿 | 动作分支及较早视觉契约；尚未合入 |
| 本地前端归档 | `前端/现有资料/机械臂Web前端设计文档_2026-11-04/机械臂Web前端设计文档_2026-11-04/` | 页面能力、历史模拟验证及待接入事项 |

本地归档不是可运行工程，未包含 `contracts.ts`、`mock.ts`、`session.ts` 等业务源码，不能从截图或文件摘要还原这些文件的完整接口。原核对时，远端三个来源分支均无正式 `web/` 工程；本次交付的 Vue 工程独立维护在 `codex/frontend-console`。

归档中的需求报告、概要设计、最小演示、ADR-0001 和术语表，与本次 GitHub `main` 对应文件在统一换行后内容一致。旧课程资料中的泛化字段和人员分工不能覆盖当前仓库。当前是私有仓库，其快照没有发送给 Flash。

来源编号如下，后文按编号引用。原始快照保存在资料工作区，不随源码提交；远端依据按下列完整提交号与关联 Issue／PR 复核。

- S1：`main/docs/需求报告.md` 第二、三、六、七节；`main/docs/概要设计.md` 第三至五节；`main/GLOSSARY.md`。
- S2：`main/docs/adr/0001-atlas-runtime-and-task-state.md`，已接受的 Atlas 部署与权威状态决定。
- S3：`main` 的 `dofbot_info/srv/BatchControl.srv`、`BatchStatus.srv`、`SessionHeartbeat.srv`，以及 `msg/BatchEvent.msg`、`Detection.msg`、`srv/Scan.srv`。
- S4：`main` 的 `dofbot_sorting/README.md`、`ros_client.py`、`ros_substitute.py`；它们是接口与替身证据，不是完整业务实现。
- S5：PR #23 的 `dofbot_sorting/VISION.md`、`vision.py`、`preprocess.py`、`images.py`、`vision_config.py`。
- S6：PR #18 的 `docs/vision-scan-contract.md` 和 GitHub Issue #22；补充条款仍待团队审阅。
- S7：本地归档的 `00_阅读说明.md`、前端 `README.md`、`DEVELOPMENT.md`、`VISUAL-RESTORATION.md`。
- S8：GitHub Issue #1、#9、#10、#11、#22 及 PR #18、#23。#10 和 #22 本次均无评论，不能将未勾选的验收项视为已经确认。
- S9：2026-11-05 重新读取的 Issue #1 全部 46 条 User Stories，以及 #6–#13 中相关实施、依赖和验收要求。覆盖核对见 [用户故事与前端信息覆盖核对](frontend-user-story-coverage.md)。本次补核不替代 2026-11-04 的代码基线。

ROS 包路径统一为 `remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/` 下的相应包；快照将原路径完整保留。

## 2. 前端必须遵循的业务边界

浏览器通过 HTTP 访问 Atlas 上的 FastAPI；FastAPI 通过 ROS 2 Service 调用任务协调。任务协调持有批次权威状态，并通过存储模块成为 SQLite 运行记录唯一写入方。Web 查询记录和图像，不直接调用舵机、Motion Action、相机取流或扫描服务。在线模块集中 Atlas，电脑承担浏览器入口。[S1、S2]

首版每批声明一至四种不同颜色，每色最多一块。颜色与分类区为：

| 颜色值 | 中文颜色 | `garbage_class`／分类区标识 | 展示名称 |
| --- | --- | --- | --- |
| `red` | 红色 | `harmful` | 有害垃圾 |
| `green` | 绿色 | `kitchen` | 厨余垃圾 |
| `blue` | 蓝色 | `recyclable` | 可回收物 |
| `yellow` | 黄色 | `other` | 其他垃圾 |

这些是课程积木的映射，不表示系统能识别真实垃圾语义。预期目标在启动时即获得 `target_id`；即使从未检出，也必须保留其处理结果。检测候选则以 `(scan_id, detection_id)` 关联，不能当作跨帧目标。[S1、S3]

前端展示“动作完成”，实际正确投放由现场人员另行核验。不能把动作完成数或模型分数改称分拣成功率。连续视频、暂停续跑、动作自动重试、同色多件和语音手势均不属于当前首版承诺。[S1]

2026-11-05 用户选择延续现场验收记录方式：实际投放结果继续由现场人员记录在验收表中，本轮网页不增加逐件人工投放核验录入，也不新增对应写入接口。

## 3. 已有 ROS 接口与 HTTP 接入边界

下表的 `/sorting/...` 是 Atlas 内部 ROS 名称，不是浏览器 HTTP URL。命名来自默认 `namespace="sorting"` 的客户端和替身；部署重映射须另行记录。[S3、S4]

| 能力 | ROS 名称与类型 | 请求字段 | 响应字段 |
| --- | --- | --- | --- |
| 启动、停止、异常关闭 | `/sorting/batch_control`，`BatchControl` | `action:string`、`expected_colors:string[]`、`batch_id:string`、`session_id:string`、`review_note:string` | `accepted:bool`、`batch_id:string`、`state:string`、`reason:string` |
| 按批次查询 | `/sorting/batch_status`，`BatchStatus` | `batch_id:string` | `found:bool`、`batch_id:string`、`expected_colors:string[]`、`state:string`、`reason:string`、`review_note:string`、`updated_at:string` |
| 浏览器心跳转发 | `/sorting/session_heartbeat`，`SessionHeartbeat` | `batch_id:string`、`session_id:string` | `accepted:bool`、`reason:string` |

`BatchStatus` 空 `batch_id` 选取最新批次，这是当前接口注释和替身行为；它不能证明这个批次属于某一次超时启动。`found=false` 是未找到批次，不应伪装成已结束或设备就绪。[S3、S4]

当前客户端 Service 默认等待预算为 5 秒；这是代码默认值，不是已实测的正式 HTTP 超时。它拥有自己的 executor 并顺序调用，不能仅凭存在这个 helper 就宣称完成了 FastAPI 的异步接入和线程生命周期管理。[S4]

### 3.1 控制字段的条件与返回语义

| 操作 | 必须提供 | 不适用字段 | 接受后的含义 |
| --- | --- | --- | --- |
| `start` | `expected_colors` 为一至四种合法且不同的颜色；`session_id` | 不由前端指定 `batch_id`；不提供 `review_note` | 协调创建批次并返回真实编号和状态 |
| `stop` | `batch_id`、`session_id` | 不声明新颜色，不提供检查说明 | 请求流程停止；返回 `stopping` 时仍需等待最终结果 |
| `close_review` | `batch_id`、`session_id`、非空且非纯空白的 `review_note` | 不声明新颜色 | 只关闭 `needs_review` 批次，保存说明后转 `stopped` |

ROS 消息没有“省略字段”的 JSON 语义：字符串和数组始终存在，不适用时通常为空字符串或空数组。HTTP 是否省略或使用空值仍待约定，不能直接从 ROS 默认值推定 JSON Schema。[S1、S3、S4]

`accepted=false` 表示拒绝，必须展示原因；不能只根据 HTTP 传输成功就显示操作完成。控制超时表示结果未确认，不能自动重发启动、停止或异常关闭来推测结果。先查询权威状态，缺乏关联证据时保持控制结果待核对。[S1、S7]

以下只是 ROS 字段的可读展开，不是新增 HTTP 请求格式：

```json
{
  "action": "start",
  "expected_colors": ["red", "blue"],
  "batch_id": "",
  "session_id": "session-example",
  "review_note": ""
}
```

### 3.2 当前尚未形成 HTTP 契约的能力

现有文件没有冻结 HTTP 方法、URL、状态码、JSON 包装、空值规则及错误代码。本次不虚构 `/api/...` 路由。[S1、S7、S8]

| 浏览器所需能力 | 当前已有依据 | 接入前必须补齐 |
| --- | --- | --- |
| 状态概览与启动就绪条件 | 需求定义相机、推理、机械臂、标定和存储检查 | 就绪 DTO、不可用原因、数据时间与版本；`BatchStatus` 没有这些字段 |
| 当前任务全貌 | `BatchStatus` 仅返回批次摘要 | 稳定目标列表、各目标状态、当前阶段、最近扫描、统计及时间字段 |
| 事件展示与重连补查 | `BatchEvent.msg` 及记录要求 | 历史读取方式、游标或版本、顺序、去重和缺口补查；消息定义不证明已有 Topic 或持久化查询 |
| 控制结果核对 | `BatchControl` 和按编号查询 | 请求与结果的服务端关联；启动响应丢失时前端可能连 `batch_id` 都没有 |
| 会话与多页面操作 | `session_id`、心跳；用户已确认一个控制会话、其他页面只读及刷新恢复 | 会话创建、持有者查询、服务端权限核验、刷新恢复、第二标签识别、失效和接管接口；当前状态响应不含持有者 |
| 批次详情与历史 | 用户已确认直接浏览、时间倒序分页、时间范围／批次状态筛选、编号查找及异常快捷筛选 | 历史列表与详情 DTO、查询参数、时间边界、稳定排序、分页协议及耗时边界；不得因异常关闭而丢失异常筛选依据 |
| 图像读取 | 按 `scan_id` 和 `kind` 的逻辑契约；PR #23 的图片存储边界 | 实际 HTTP 路径、Content-Type、错误体、缓存及扫描元数据读取方式 |

不能仅凭“最新批次的颜色相同”核对一次超时启动；也不能将每次查询时生成的时间当作真实设备状态采样时间。替身 `updated_at` 在查询回调中赋当前时间，无法证明设备信息新鲜度。[S4、S7]

### 3.3 用户确认的控制与查看方式

2026-11-04 用户确认：一个浏览器会话负责启动、停止和异常关闭，其他页面只查看；控制页面刷新后，重新查询服务端并恢复原有会话。

- 服务端核验控制归属，页面据其结果启用或禁用控制入口。隐藏按钮不能代替服务端核验。
- 控制页刷新后先取得权威状态和原有会话归属，再恢复控制入口，不自动重发启动、停止或关闭请求。
- 其他页面及第二标签保持只读，不因打开页面或查看三维动画而续期控制心跳。后端仍不得自行维持心跳。
- 原会话过期、归属变化或无法确认时，明确显示当前控制不可恢复，按后续确定的规则处理；不自动抢占或创建第二个控制会话。

会话标识的创建、刷新恢复方式、持有者查询、失效及人工接管接口仍待 Web 与协调负责人确定。本决定不引入账号登录需求，也不表示现有替身已经实现权限仲裁。

## 4. 状态、阶段与页面行为

三种状态必须分开建模。[S1、S3]

| 对象 | 合法状态 | 页面含义 |
| --- | --- | --- |
| 批次 | `running`、`stopping`、`completed`、`completed_with_skips`、`stopped`、`needs_review` | 正在处理、正在停止、全部动作完成、结束但有跳过、已停止、需人工确认 |
| 预期目标 | `pending`、`processing`、`completed`、`failed`、`skipped`、`unknown` | 待处理、处理中、动作完成、明确失败、未执行并跳过、执行结果未知 |
| 动作 | `accepted`、`running`、`completed`、`failed`、`unknown` | 指令接单、执行中、控制序列结束、明确失败、结果未知 |

`unknown` 不是新增批次状态，`needs_review` 不是目标的最终结果。`idle` 可以作为“当前没有批次”的界面描述，不能加入已有批次枚举。`paused` 和恢复操作不属于首版。

批次阶段为 `observing/recognizing/locating/executing`；动作阶段另有 `approaching/gripping/lifting/transferring/releasing/returning_to_observe`，不能混为同一组状态。[S1、S4]

正常停止立即禁止选择新目标；有当前动作且设备状态明确时等待它结束并返回观察姿态，再进入 `stopped`。设备或执行结果不明时转 `needs_review`。Web 停止不能标为急停，也不能用前端倒计时推算机械臂已停止。替身会直接返回 `stopped`，因为它没有协调真实动作，这不能替代正式停止流程。[S1、S2、S4]

`needs_review` 提供独立的检查关闭入口和必填说明；关闭后不恢复原批次，不清除既有 `failed/unknown` 结果。未执行目标按原因记 `skipped`，已发指令但结果未知的目标保留 `unknown`。统计按每个 `target_id` 的权威结果计算一次，不能按事件条数累加。[S1]

网络连接状态另行展示为连接中、已连接、过期或断线，保留最近一次已确认数据及其时间。重连只查询与补齐记录，不重放控制请求。浏览器真实心跳必须转给协调节点，后端不能自行代发续期。归档中的 800 毫秒轮询、2000 毫秒心跳仅为模拟值；正式心跳、失联窗口、查询周期和超时预算仍待联调固定。[S1、S2、S7]

## 5. 事件字段

已有 `BatchEvent.msg` 字段均为 `string`：[S3]

| 字段 | 语义 |
| --- | --- |
| `event_id`、`batch_id` | 唯一事件编号及所属批次；按事件编号去重 |
| `scope`、`state` | `scope=batch/target`，据此解释批次或目标状态 |
| `target_id` | 目标事件必填；批次级故障不编造目标 |
| `command_id`、`scan_id` | 有对应动作或扫描时关联 |
| `garbage_class` | 有明确类别时使用四种分类标识 |
| `phase` | 批次处理阶段，有依据才展示 |
| `occurred_at` | Atlas 生成的带时区 ISO 8601 时间 |
| `reason` | 失败、跳过、未知、需人工确认及人为或失联停止时必填 |

同一目标可以有多条过程事件；完整保留事件，最终结果只统计一次。展示北京时间是现有前端的约定，接收时仍须按带时区时间解析，不把浏览器本地时间当成服务端事件时间。[S1、S7]

### 5.1 用户确认的历史查询范围

2026-11-05 用户确认本轮历史记录支持直接浏览与查找，包含以下能力：

- 默认按时间从新到旧排列，分页浏览。
- 按时间范围和批次状态筛选。
- 按批次编号查找。
- 快捷查看含失败、未知或需人工确认情况的批次。

筛选依据为服务端保存的批次、目标和事件；人工关闭异常批次后，既有失败或未知记录仍应可查。查询参数名、时间字段及区间边界、稳定排序、页大小与分页协议由 Web／协调／存储负责人补齐，不据此认定现有后端已支持。仅有 `skipped` 是否纳入异常快捷筛选尚未作决定；已确认的最低范围为失败、未知和需人工确认。

## 6. 扫描与图像读取

### 6.1 扫描消息保持已有定义

扫描由协调模块调用 `/sorting/scan`，不是前端控制入口。[S3]

- 请求：`batch_id:string`、`scan_id:string`。
- 响应：`scan_id:string`、`status:string`、`detections:Detection[]`、`image_space:string`、`model_version:string`、`original_image_ref:string`、`annotated_image_ref:string`、`reason:string`。
- `Detection`：`detection_id:string`、`color:string`、`bbox_px:int64[4]`、`score:float64`。
- 状态固定为 `OK/CAPTURE_ERROR/INFERENCE_ERROR/IMAGE_SAVE_ERROR`。正常空结果是 `OK` 加空列表，仍保存图片，不表示批次结束。
- 框为 `[left,top,right,bottom]`，右下不包含；分数为有限的 `[0,1]` 数值。同色候选保留，由协调判断冲突。

不往扫描消息增加 `method`、垃圾类别、`no_target` 或图像字节。通信超时是客户端错误，不添加扫描状态。文件保存失败不能当作正常空检测。[S1、S3、S5]

### 6.2 按 GitHub 最新视觉分支适配

PR #23 的最新实现将原图保存为原始相机空间，将标注图及检测框放在配置指定的标定空间。`raw_to_image` 可以是非恒等变换，因此两图不保证同尺寸或同坐标。前端优先显示服务端标注图；若自行绘框，必须取得匹配的空间和尺寸，不能直接叠到原图。[S5]

最新实现输出框还原至标定空间后用 `round()` 取整，不在输出阶段裁剪；越界候选交定位边界分别拒绝，只有绘制时裁剪。前端不能按旧文档认定所有响应框都在图内，也不应自行修改坐标后回传为可抓取位置。[S5]

最新 `FileImageStore` 的资源为：[S5]

```text
<image_root>/<scan_id>/original.png
<image_root>/<scan_id>/annotated.png
<image_root>/<scan_id>/scan.json
```

返回引用为 `<scan_id>/original.png` 和 `<scan_id>/annotated.png`。`scan_id` 全局不可复用；编号为 1–128 个 ASCII 字母、数字或 `_.-`，首字符为字母或数字。`batch_id` 记在元数据内，不能从目录层次猜测关联。

`FileImageStore.read(scan_id, kind)` 的 `kind` 只接受 `original/annotated`，返回 `scan_id/kind/media_type/image_bytes`，当前图片为 `image/png`；不存在或损坏时明确报错，不回退到其他拍摄。HTTP 适配和 SQLite 关联仍是 #9/#10 的工作。

浏览器获取图片内容与 ROS 扫描返回文件引用是两层接口。Web 可以按编号读取文件并返回 JPEG/PNG 内容；需求中的 `image_bytes` 不等于要求 JSON 中包含 Base64，也不意味着应给 `Scan.srv` 增加二进制字段。[S1、S5]

`scan.json` 有采集 UTC 时间、模型和配置／标定标识、两种图像空间与尺寸、候选、letterbox 参数及阶段耗时。它不是现有 `Scan.srv` 的扩展字段，也不是已发布的 HTTP 元数据接口。前端若展示这些信息，须先约定 Web 的读取契约。[S5]

### 6.3 页面加载约束

2026-11-04 用户确认默认显示带框标注图，支持切换同次拍摄的原图及放大查看，本轮不增加并排查看。切换与放大只影响图片显示，不触发扫描或修改检测坐标。

原图和标注图按同一个 `scan_id` 切换；保留编号与拍摄信息。图像不存在显示明确空态或错误；显示上一帧时标明它是此前拍摄，不能用旧图冒充本次成功结果。切换编号后丢弃迟到响应，创建的 Blob URL 及时回收。[S1、S7]

当前“最近识别画面”是离散任务图片，不是实时视频。前端刷新图片不能自行触发新的扫描。视频若要纳入本轮，须另行确认需求及视觉独占相机的资源边界。[S1、S5]

### 6.4 用户确认的主展示区与后期动画预留

2026-11-04 用户确认以识别画面为主，其他信息为辅；后期采用三维机械臂模型随实际关节角度运动，与识别画面共用主窗口，可以切换。识别画面沿用按 `scan_id` 关联的结果。

以下为本轮记录的扩展约束，不是已经存在的服务或冻结的字段：

- 展示窗口保留识别结果和机械臂动画两种内容的切换位置；动画后期实现，未接入时明确显示尚未接入，不播放假数据冒充真实姿态。
- 识别视图继续使用现有扫描及图像关联。动画采用独立只读数据适配边界，不能以图像候选或控制指令本身推定机械臂实际位置。
- 三维模型由实际关节回读数据驱动。接口需能表达关节标识、实际回读角度、明确单位及采样时间，并说明有效性与过期处理。关节与模型的对应、旋转方向、单位和零点转换须核实；指令值与回读值分开解释，不能将动作阶段当作实际姿态。
- 切换展示内容只影响查看方式，不隐式发起扫描、运动或控制会话接管。数据断线或过期时保留其时间和不可确认状态，避免把最后一帧姿态当成当前设备事实。
- 三维模型资源、关节映射、夹爪展示、动态数据获取协议与更新频率仍待确认。只有相关实际数据可用时才展示对应部件的真实状态。本轮不预设已有 `JointState` 数据源、WebSocket 或固定 HTTP 路径，不修改公共消息。

后续核实模型资源及实际数据来源，由动作、协调与 Web 负责人确认最小数据契约；预留不能替代设备回读能力验证。本轮不实现三维动画或启动设备采样。

## 7. 冲突与缺口的处理结论

| 项目 | 本地或较早说法 | GitHub 最新证据 | 本次处理 |
| --- | --- | --- | --- |
| 批次枚举 | 早期资料泛列 `idle/paused/failed/unknown` | `main` 明确六种批次状态 | 使用六种批次状态；未知结果归目标／动作，断线为界面连接状态 |
| 图像空间 | PR #18 契约和 #22 要求框、标注图对应相机原图 | PR #23 允许标定空间，原图独立保存 | 前端按最新实现适配，禁止默认同空间；团队仍需同步 #22 契约后合入 |
| 框取整和越界 | 旧契约左上向下、右下向上取整并裁剪 | PR #23 使用 `round()`，输出不裁剪 | 按最新输出解释，绘制裁剪不改变数据；不以旧越界规则拒绝整个扫描 |
| 图像文件组织 | 旧契约按 `batches/.../scans/...`，标注 JPG、`metadata.json` | PR #23 按 `<scan_id>/`，两类 PNG、`scan.json` | Web 使用资源读取边界，不硬编码旧目录或后缀 |
| 图像二进制 | 扫描无字节；需求 `ImageResult` 有字节 | 两者是 ROS 扫描与 Web 资源两层 | 不是冲突，分别保留；HTTP 返回格式仍需确定 |
| 停止立即结束 | 替身回调直接设 `stopped` | 正式需求允许 `stopping` 等待当前动作 | 页面支持中间态，不能把替身当完整业务状态机 |
| 心跳和查询周期 | 模拟 2000／800 毫秒 | 正式窗口待实测 | 不写死为端侧指标或验收参数 |
| 超时核对 | 内存演示按同会话、颜色辅助核对 | ROS 无请求编号、状态无会话持有者；正式需求要求权威核对 | 明确为 W6 阻塞项，不复制演示判据 |
| 页面完整数据 | 归档描述目标、事件、阶段、就绪信息 | `BatchStatus.srv` 只提供摘要 | 补充 HTTP／只读存储聚合契约，不擅自修改公共 ROS 字段 |
| 实现完成度 | 归档记有 9 项行为／11 项浏览器测试 | 远端尚无正式 Web 工程，#9/#10 未完成 | 只认定历史模拟证据，不能宣称真实后端联调通过 |

“以 GitHub 最新为准”在此落实为：已合入的业务和公共消息按 `main`；最新功能分支的实际输出单独作为待接入基线。不得把未合入分支宣称为主线完成，也不继续用旧文件名或坐标规则指导新适配。PR #23 与 #22 的矛盾应由视觉、定位和协调负责人共同同步，前端不通过改消息或伪造转换解决。

## 8. 接入前验收与本轮证据

真实前端接入应覆盖以下可观察行为：

1. 合法颜色、设备与存储就绪才允许启动；后端仍执行权威校验。重复点击不产生多个批次。
2. 启动超时及迟到响应不自动重发；重连后有服务端关联证据，或继续明确显示结果待核对。
3. 停止可显示 `stopping`；未知结果和人工检查说明不被关闭操作抹掉。
4. 真实浏览器失联按约定窗口传递，后端不续期；只读页或第二标签不能无意维持控制会话。
5. 目标按编号统计，事件重复或乱序不导致重复计数；重连可补齐记录。
6. 按扫描编号读取图片，覆盖空检测、取像／推理／保存错误、图片缺失和迟到响应；图像空间正确。
7. FastAPI 提供静态资源与页面路由；API 或图片的错误不得回退成 HTML 页面。
8. CI 及 Atlas 证据明确区分模拟、ROS 替身、真实相机／模型及实体动作。F3 延迟需测量，不能仅由轮询周期推算达标。

接口核对阶段完成了来源读取、远端版本核对、消息字段与静态调用路径核对、文档比较和资料提取审核。后续 Vue 实现与软件验证见 [检查记录](test-records/2026-11-05-web-console.md)，不以浏览器固定响应代替 FastAPI、ROS、Atlas 或实体动作验证。

关联 [Issue #24](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/issues/24)、[#10](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/issues/10)、[#9](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/issues/9)、[#22](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/issues/22) 和 [PR #23](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/pull/23)。
