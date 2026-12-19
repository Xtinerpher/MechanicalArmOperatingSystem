# 功能与接口保留映射

本表是后续重构的逐项验收清单。F 编号也是 [设计参考矩阵](DESIGN_REFERENCE_MATRIX.md) 与 [回归计划](INTERACTION_AND_IMPLEMENTATION_PLAN.md) 的关联键。证据缩写 E01–E15 见 [当前分析](CURRENT_SYSTEM_ANALYSIS.md)。

新架构入口：**作业**＝分拣作业；**检查**＝设备与视觉检查（只读）；**记录**＝运行记录；**全局**＝三者共享的状态/会话与异常。风险“高”表示必须进行状态及接入回归，不表示必须修改接口。

## 1. 旧功能 → 新入口

| ID | 现有功能 / 当前入口与代码 | 接口或状态来源 | 建议新入口与操作 | 预计改造方式 / 兼容性风险 |
| --- | --- | --- | --- | --- |
| F01 | 加载配置、缺配不可控制；App/E01、E05 | A00；gateway.mode | 全局配置失败面板，提供重新读取/查询说明 | 保留 UnconfiguredGateway；不自动改 demo；高 |
| F02 | 页面身份、只读/控制身份；顶部/E04、E05 | A01/A02，session，localControl | 全局会话位置常驻，区分服务端角色与本页锁 | 不新增账号登录或把角色当权限可编辑；高 |
| F03 | 显式申请控制权；顶部/E04 | A08 claim；Web Locks | 全局“申请控制权”；准备区给同一入口 | 一个动作源；复制标签、LAN 身份继续隔离；高 |
| F04 | 空闲释放控制权；顶部/E04 | A09 release；isActive/canControl | 全局会话菜单中有文字“释放控制权” | 运行、停止中、needs_review 禁止释放，保留原因；高 |
| F05 | 心跳、租约、本地锁、pagehide/pageshow；无独立按钮/E04 | A07；expires_at/heartbeat_interval_ms | 全局“本页控制/只读/租约失效”反馈 | 保留单实例 useConsole；导航不重复启心跳；高 |
| F06 | 快照、连接提示、重新查询；监控 notice/E04 | A02，connected/error/connectionError | 全局连接与异常带；重新查询只读取/核对 | 保留最后数据并标此前/待确认；高 |
| F07 | 最近三批点击详情；左侧/E02 | A03，recent，当前批次去重合并 | 导航下“最近批次”原入口保留，点击开详情侧区 | 不把最近项选择变为切换控制批次；中 |
| F08 | 新建、选 1–4 色、每色一块、垃圾类别映射；准备/E03、E11 | expected_colors；COLORS/validColors | 作业准备区域，四个明确复选项，原全局新建入口仍在 | 不开放同色重复任务；不混淆多候选与多个预期目标；高 |
| F09 | 摆放要求；准备/E03 | readiness.placement_instructions | 准备区紧邻启动前置条件，可折叠但标题及阻塞可见 | 原文全部保留；缺失写未取得，不自动打勾现场已检查；中 |
| F10 | 五设备就绪、原因、确认时间，预期颜色/数量；设备弹窗/E03 | A02/readiness，effectiveColors | 全局设备摘要 → 详情抽屉；检查→设备；准备区显示阻塞项和选色摘要 | 不将 UI 在线推成硬件已就绪；缺失/断线为未知；高 |
| F11 | 启动批次；准备提交/E03、E04 | A05 action=start | 作业准备底部唯一主操作 | 保留颜色、设备、active、会话、在途校验及原请求保存；高 |
| F12 | 停止批次、stopping 等待；监控标题/E02、E04 | A05 action=stop；batch.state | 作业固定控制区；其他视图全局带可展开同一“停止批次” | 立即提交流程停止，不增加妨碍停止的确认；不称急停/暂停；高 |
| F13 | 超时结果待核对、原请求查询/收敛；notice/E04、E05 | A06/A10；原 ControlRequest/uncertain | 全局“控制结果待核对” → 查看请求编号/查询结果 | 保持完整原请求，GET 后必要时 resolve，不重发 start/stop；高 |
| F14 | 接受后等待权威状态；notice/E04 | pendingResult；A02/A05 | 控制区“请求已接受，等待服务端状态” | 不直接把 UI 设 running/stopped；终止条件依旧；高 |
| F15 | 批次状态、细进度、四阶段；监控/E08 | batch.state/phase；targets 终态计数 | 作业编号下细线与阶段；全局简写当前批次状态 | 不计时推进、不把前序阶段标成功、不新增批次枚举；高 |
| F16 | 当前动作说明；画面下/E07 | phase + action_detail | 图像邻近动作上下文、目标区当前阶段 | 文字来自服务端；不细分虚构抓取子阶段或机械位置；中 |
| F17 | 同次扫描标注图/原图切换、空态、错误；ImageViewer/E07 | A11；latest_scan；两类 ImageInfo | 作业和检查图像工具条；记录详情仍只看扫描图片 | 保留原/标注分开空间、Blob 生命周期、迟到丢弃；高 |
| F18 | 放大图像；图像工具条/E07、E10 | 当前 Scan + kind | 独立放大层覆盖当前工作区，退出回原位置 | 不覆盖记录选择；图片失败明确显示；中 |
| F19 | 图像信息：scan_id、采集时间、空间、尺寸、模型/标定；折叠/E07 | Scan/ImageInfo | 图像“信息”折叠；检查右侧证据；详情复用 | 采集时间仍只在图像信息；缺失不补；禁止尺寸相同推同空间；高 |
| F20 | 候选编号/颜色/分数、扫描错误/版本；辅助识别/E06 | latest_scan.detections/status/reason | 检查：图像旁候选；作业：图像邻接折叠候选，异常时提示 | 全部同色候选保留；可选只读框高亮，不能选抓取目标；高 |
| F21 | 预期目标状态、理由、scan/command/recheck；任务折叠/E06 | Batch.targets | 作业右侧常驻目标列表；选中后下方关联事件/证据 | ID 关联；不能凭颜色断言具体 detection 被执行；高 |
| F22 | 动作完成/失败/跳过/未知四项及零值；结果表/E11 | countResults(targets)，target_id 去重 | 作业目标区、记录行/详情完整保留，可加同口径小条形摘要 | 四项不能合为成功率；unknown 不被关闭变 completed；高 |
| F23 | 最新两事件/全部事件、时间/编号/原因/scan/command；辅助区/E06 | batch.events；uniqueEvents | 作业底部事件面板，异常摘要常驻；检查和记录详情联动 | event_id 去重、时间排序；缺失阶段不补；批次事件非系统日志；中 |
| F24 | 批次详情、异常详情、关联版本与记录；最近/历史/辅助按钮/E10 | A04；Batch | 原三个入口均开详情侧区，记录页可扩大详情 | 只读显示；避免外观选择驱动 useConsole.active；中 |
| F25 | 勾选现场检查、必填备注、关闭异常；needs_review/E10 | A05 action=close_review | 全局异常 → 作业处置区 → 专用确认弹窗 | 仅 needs_review，提交捕获 batch_id；关闭转 stopped，不重试动作；高 |
| F26 | 历史批次编号查找；历史/E09 | A03.search | 记录工具条，URL 保持条件 | 继续服务端筛选，不只筛当前页；中 |
| F27 | 起止日期、非法范围提示；历史/E09 | A03.from/to；后端默认 Asia/Shanghai | 记录日期控件、字段旁错误；显式标日期时区 | 维持服务端日期边界；不能取浏览器时区替代；中 |
| F28 | 六种批次状态筛选；历史/E09 | A03.state；BATCH_STATES | 记录工具条 | 不新增 paused/failed 批次筛选或任意排序；低 |
| F29 | 仅看异常；历史/E09 | A03.anomaly；has_anomaly/failed/unknown/needs_review | 记录“全部/异常”快捷筛选，共用原查询 | 单纯 skipped 不自动算异常；关闭后的异常可查；高 |
| F30 | 分页、总数、查询等待/错误重查/空态；历史/E09 | A03.page/page_size/total | 记录表格底部；筛选保持页码与返回位置 | 默认先保留每页4条；以后页大小控件仅用1–50协议范围，非本次必做；中 |
| F31 | 展开/收起辅助信息；图像工具条/E07 | 本地 panel | 作业保持“展开/收起辅助信息”按钮及键盘名称 | 收起的是辅助内容，主控/异常/重新展开入口常驻；中 |
| F32 | 机械臂三维切换及“暂无关节数据”；主监控/E07 | 本地 view；JointReadback 仅类型 | 仅作业主展示保留入口与真实空态 | 不移入历史，不生成姿态；未来数据协议另议；高 |
| F33 | 显式 demo、7种场景、角色与缓存隔离；顶部/E05 | ?demo=1；DemoGateway | 保留开发演示独立入口及显著示例标记 | URL 切换必须保留 demo 参数；不得混入真实缓存或调用 API；高 |
| F34 | 对话框、键盘、焦点、减少动态、图片替代文字；E07/E08/E10 | 原生 dialog、ARIA、CSS | 全局统一交互基础组件；图像和处置保留键盘可达 | 页面/抽屉焦点回原入口；全局消息不高频打断；中 |

## 2. HTTP 接口清单与保留边界

实际配置仅列五条路由；session、claim/release、control-requests 是 HttpGateway 内的额外固定路径，**不得只保留配置里的五项**。

| ID | 方法与路径 | 关键输入/输出、调用者 | 新架构覆盖 |
| --- | --- | --- | --- |
| A00 | GET `console-config.json`（按 document.baseURI） | routes 5项、pollIntervalMs、requestTimeoutMs；createGateway | F01、F33；缺配禁控，demo 显式分流 |
| A01 | GET `/api/v1/session` | 页面身份/签名凭据；bootstrap，不隐式 claim | F02/F05；token 不进入 URL/分享/日志 |
| A02 | GET `/api/v1/snapshot` | Bearer；batch、readiness、session | F02/F06/F10/F14–F23；始终单份快照 |
| A03 | GET `/api/v1/batches` | search/from/to/state/anomaly/page/page_size；后端还支持 timezone，前端未传、默认上海；items/total/page/page_size | F07、F26–F30；保留请求和响应页码核验 |
| A04 | GET `/api/v1/batch?batch_id=…` | batch_id；完整 Batch 或明确404 | F24；返回编号必须匹配，不能借当前批次填详情 |
| A05 | POST `/api/v1/control` | request_id/action/expected_colors/batch_id/session_id/review_note；accepted/state/reason/request_id，409可为明确拒绝 | F11/F12/F25，F13/F14；保留三个 action，字段严格且关联原请求 |
| A06 | GET `/api/v1/control-requests/{request_id}` | 原请求状态 accepted/rejected/not_found；Bearer | F13；not_found 不等同明确拒绝 |
| A07 | POST `/api/v1/heartbeat` | batch_id/session_id；accepted/reason | F05；只有真实控制页面续租，后端不代续 |
| A08 | POST `/api/v1/session/claim` | 同源、Bearer；accepted/角色与租约相关结果 | F03；始终显式申请 |
| A09 | POST `/api/v1/session/release` | 同源、Bearer；accepted/reason | F04；不允许活跃批次 |
| A10 | POST `/api/v1/control-requests/{request_id}/resolve` | 完整原 ControlRequest；冻结未见决策的迟到接受，或返回已有决策 | F13；不是重放动作，不能用新 request_id |
| A11 | GET `/api/v1/images/{scan_id}/{original\|annotated}` | ImageInfo.url；图片二进制，目前后端 PNG；失败明确返回 | F17–F19；不改Scan.srv、不传本地文件路径、不借旧图 |

A00–A11共12项：运行配置资源1项、HTTP业务端点11项；control的三个action分别由F11/F12/F25核验。接口表不会因为页面拆分而新增调用渠道。

所有请求仍使用同源、`credentials: same-origin`、无缓存、拒绝重定向、JSON校验；控制路径保留 Origin 与 Bearer 校验。新面板不能分别创建身份、锁或心跳。

静态页面已允许 `/`、`/monitor`、`/records`；并非任意 SPA fallback。第一阶段采用根路径查询参数 `/?view=run|inspect|records`，详情/过滤同样写 query；兼容已有 monitor/records 入口。避免直接新增 `/devices`、`/batches/:id` 使刷新404。URL 只保留查看状态，不含 session、token、未决控制请求或处理备注。

## 3. ROS 与持久化边界

| 数据或动作 | 现有路径/类型 | 保留方式 |
| --- | --- | --- |
| Web→协调 | `/sorting/batch_control`，`BatchControl` | 三个 action 全部通过 HTTP→RosGateway；UI 不直接调 ROS |
| 会话、心跳、就绪 | `/sorting/control_session`、`/sorting/session_heartbeat`、`/sorting/runtime_readiness` | role 与 readiness 权威源不改变 |
| 原请求查询/收敛 | `/sorting/control_request_status`、`/sorting/control_request_resolve` | HTTP 恢复语义透传，不将超时改失败 |
| 内部状态查询 | `/sorting/batch_status`，`BatchStatus` | 原内部客户端保留；不误当完整前端快照 |
| 协调→视觉 | `/sorting/scan`，`Scan.srv` / `Detection.msg` | 视觉独占相机、返回候选和文件引用；前端刷新不扫描 |
| 协调→执行 | `/sorting/motion`，`Motion.action` | 前端停止批次不等于取消 Action；不触碰控制逻辑 |
| 内部运动学 | `Kinemarics` 客户端/课程运动学服务 | 不因设计新增浏览器运动学编辑器或直连；namespace/部署映射保持原配置 |
| 数据和图像 | 协调进程唯一写 SQLite；Queries只读；按scan_id查图 | 不写/迁移旧库，不让前端或视觉成为写入方 |

`I/srv/Scan.srv` 和 `I/msg/Detection.msg` 保持原字段及四种扫描状态；bbox仍为整数半开框，同色多候选不能合并。浏览器目前没有接入 ROS Topic 或 WebSocket；“实时状态”是轮询快照，不承诺连续视频或全速遥测。

## 4. 新可视化与现有数据的边界

| 可视化建议 | 数据能否支持 | 实施范围与限制 |
| --- | --- | --- |
| 五设备状态链 | A02可支持 | camera/inference/arm/calibration/storage及原因；连线仅职责关系，不模拟通信流量或故障根因 |
| 目标状态列表+四项结果摘要 | targets可支持 | 小样本最多4目标，用列表/小条形而非仪表大屏；语义不变 |
| 四阶段状态条 | phase可支持且已存在 | 当前阶段高亮；不显示推断耗时、全流程百分比或前序成功勾 |
| 图像-候选定位高亮 | 当前 latest_scan可条件支持 | 仅annotated空间，用SVG覆盖已验证标注图；不能叠原图；可先只联动行与编号而不绘框 |
| 目标→事件过滤 | target_id、command_id、scan_id可支持 | 一个目标的事件集合可确定；target→具体detection没有明确映射，不猜 |
| 事件→旧扫描图片 | 事件scan_id+A11可读图片；完整旧扫描元数据不提供 | 可作为后续纯前端只读增强，独立解码图片标为历史证据；无元数据不绘框、不显示分数/版本。首阶段只联动latest_scan并显示其他扫描编号 |
| 历史全库统计、耗时分布 | 当前前端数据不足 | 不能聚合4条分页伪装全量统计；无新增API时只显示当前页四项结果，显式标范围 |
| 可拖动时间回放、3D姿态、手动运动 | 当前不能支持 | 事件列表可按时间呈现，但不是连续时间轴回放；保留三维空态，其他能力另议契约 |
