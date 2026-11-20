# 核心交互、上下文保持与后续实施计划

本文件是未来实施建议。本次没有改动业务代码，也没有启动软件替身、ROS或设备。所有状态和动作以 [功能/接口映射](FUNCTION_INTERFACE_MAP.md) 为边界。

## 1. 批次操作的连续流程

```mermaid
flowchart TD
    A[进入分拣作业] --> B[读取配置与页面身份]
    B --> C{连接及状态可确认?}
    C -->|否| U[保留已知数据并标此前/待确认; 禁止控制; 重新查询]
    U --> C
    C -->|是| D{有未结束批次?}
    D -->|有| M[查看当前批次; 不允许新建启动]
    D -->|无| E[准备: 选择实际1至4色; 阅读摆放要求]
    E --> F{本页有控制权?}
    F -->|否| G[显式申请; 拒绝则显示原因并保持只读]
    G --> F
    F -->|是| H{设备就绪及选择有效?}
    H -->|否| I[同屏给出阻塞项; 可展开五设备详情]
    I --> H
    H -->|是| J[提交一次start并保存原请求]
    J --> K{取得相关回执?}
    K -->|明确拒绝| E
    K -->|不确定| Q[按原request_id核对; 不重新start]
    Q --> K
    K -->|接受| L[等待对应批次权威快照]
    L --> M
    M --> N[图像/目标/阶段/事件同上下文观察]
    N --> O{批次状态}
    O -->|running| N
    O -->|stopping| S[等待当前动作结束; 禁止新目标; 显示原因]
    S --> O
    O -->|needs_review| R[查看异常证据并现场检查]
    R --> T[勾选已检查; 必填说明; 提交close_review]
    T --> V[确认stopped; 保留失败/未知与异常事件]
    O -->|completed / completed_with_skips / stopped| W[原工作区看结果; 可开详情或准备下一批]
    V --> W
```

新建是显示准备草稿，不是后端创建批次；批次编号只接受服务端生成。最多每色一个预期目标，候选可以同色多个，不把候选表改成可下发运动的选择器。

### 页面路径变化

| 典型任务 | 现在 | 建议后的路径与反馈 |
| --- | --- | --- |
| 准备并启动 | 顶部申请 → 新建/准备 → 选色/摆放 → 设备弹窗查禁用原因 → 返回启动 | 作业准备同屏展示会话、颜色、摆放及阻塞；详情仍可展开；提交只一次 |
| 核对目标为何跳过 | 任务Tab展开目标 → 事件Tab找scan/command → 识别Tab查候选 → 图像信息查版本 | 保持目标选中 → 底部相关事件 → 图像旁同帧候选/信息；旧扫描不足时明确只显示编号/图片证据 |
| 查看历史时出现异常 | 切历史后监控notice不可见 → 人工返回监控发现 | 记录页全局带即时显示当前异常 → 返回作业并定位处置区；历史条件保留 |
| 详情看图再返回 | 详情弹窗 → 放大覆盖dialogType → 关闭后需重开详情 | 详情侧区 → 独立放大层 → 关闭恢复原详情/滚动/焦点 |
| 查完异常批次再找下一条 | 筛选 → 详情；切走重进条件丢失 | 记录条件/页码/record写URL → 返回列表恢复；可直接分享只读查看状态 |

这些是减少上下文丢失的预测，不是已测量点击数或完成时间改进。后续以完成典型任务和遗漏异常的情况验证。

## 2. 状态模型与可用操作

批次状态沿用六种，准备、连接、请求在途、控制权属于界面/会话维度，不混入BatchState。

```mermaid
stateDiagram-v2
    [*] --> running: 合法start被接受
    running --> completed: 所有预期目标动作完成
    running --> completed_with_skips: 正常结束且含跳过
    running --> stopping: 停止或失联且当前动作未结束
    running --> stopped: 停止且无进行中动作
    running --> needs_review: 全局异常/动作失败/结果不明
    stopping --> stopped: 当前动作结束且状态明确
    stopping --> needs_review: 设备或结果无法确认
    needs_review --> stopped: 现场检查后close_review
    completed --> [*]
    completed_with_skips --> [*]
    stopped --> [*]
```

图中动作是否发生与状态何时到达均由协调器决定；UI不执行这张图。终态后“新建”开始另一批，没有恢复原批的连线。

| 条件 | 主信息 | 允许入口 | 禁止/反馈 |
| --- | --- | --- | --- |
| 配置未取得/格式错 | 配置具体原因，设备待确认 | 查看说明，重新读取/查询 | 真实模式不退demo；不能申请或发控制 |
| 只读且连接正常 | 只读页面、设备状态、当前批次 | 看所有数据，显式申请 | 无控制心跳；不能start/stop/close_review |
| 已持控制但未就绪 | 五设备中阻塞原因 | 检查/记录/释放（无活跃批次时） | 禁止启动，显示具体原因 |
| 准备就绪且无活跃批次 | 选色、数量、摆放与就绪 | start；查看辅助信息 | 颜色无效或备注无关字段不提交 |
| 提交中busy | 对应动作正在提交 | 查看信息 | 禁止重复命令；不被后台轮询提前resolve |
| 回执接受但pendingResult | 请求已接受，等待对应batch状态 | 查看/查询 | 不用回执假造running/stopped，等待权威快照 |
| running | 当前阶段、图像、目标、四项结果 | stop；看证据/检查/记录 | 不新建启动，不释放控制 |
| stopping | 等待当前动作结束，已禁止新目标 | 查看/查询 | 不显示已停止、不重复停止、不显示恢复 |
| needs_review | 原因、unknown/failed、需现场核查 | 有控制权时现场检查后关闭 | 禁止start/自动重试；不把关闭说成设备恢复 |
| completed/含跳过/stopped | 真实结果与原异常 | 看详情、新建；空闲可释放 | unknown保留、stopped不把进度补满 |
| 断线或设备状态不可确认 | 页面连接提示、此前数据、控制状态待确认 | 查看已取数据，重新查询；历史接口若可用仍可查 | canControl为false，冻结阶段动画；不推断现场已停止 |
| uncertain | 原请求编号、原动作、待核对 | 原请求状态查询/必要收敛，现场核查 | 不新建request_id，不重发start/stop，不误判not_found为失败 |

设备就绪与浏览器连接是两个事实：HTTP可用不代表全部设备就绪；HTTP不可用也不能断言机械臂已物理停止。全局带与局部设备原因应同时保留。

## 3. 原请求与异常处置

```mermaid
sequenceDiagram
    participant U as 操作者
    participant UI as 单实例useConsole
    participant H as HttpGateway
    participant S as 后端/协调
    U->>UI: 启动/停止/人工关闭
    UI->>UI: 保存完整ControlRequest
    UI->>H: POST control一次
    H->>S: 原request_id
    alt 有明确回执
        S-->>UI: accepted或rejected并关联request_id
        UI->>S: snapshot核对业务状态
    else 传输超时/回执不可信
        UI->>UI: uncertain; 禁止新控制
        UI->>S: GET control-requests/原编号
        alt 已有决策
            S-->>UI: accepted/rejected
        else not_found
            UI->>S: POST resolve携带完整原请求
            S-->>UI: 已有决策或阻止迟到接受后的拒绝
        end
        UI->>S: snapshot; 核对失败也继续读取状态
    end
```

重构保留这一已有实现，不重新设计“重试命令”按钮。自动轮询/手动重新查询可以查询原请求，不能重发控制。pending、uncertain、断线分别呈现；查询恢复不等于自动恢复旧批次。

### 异常案例

| 异常 | 同屏反馈与下一步 | 数据边界 |
| --- | --- | --- |
| `OK`空候选 | 图像仍显示，候选“0”；等待协调后续状态 | 不宣布批次完成或无目标终态 |
| CAPTURE/INFERENCE/IMAGE_SAVE_ERROR | 具体扫描状态与reason，在作业/检查可见 | 不补图、不显示为正常空场；全局批次状态仍来自服务端 |
| 低分/定位不可用后跳过 | 目标原因+recheck_count+关联事件 | UI不自行调阈值或发复查；只显示协调结果 |
| 同色多候选 | 表格全部保留及帧内编号 | UI不选最高分、不自动决定可抓取 |
| 图像404/错MIME/错尺寸 | 当前图明确错误，另一图仍可显式选择 | 不能借上一次图像冒充同次成功 |
| 心跳/内部通信异常 | 禁控、连接/设备待确认，显示协调给出的stopping/needs_review | 不保证物理刹停时间；不由前端调用Action cancel |
| Motion失败/unknown | needs_review及原目标/命令证据 | 现场核查，未证实不改结果；无重试/续跑 |
| 历史查询失败或无记录 | 查询错误与正常空态分开 | 不清掉全局当前任务；记录页不显示伪造统计 |

人工关闭弹窗必须捕获打开时batch_id。提交前再次核对当前batch仍匹配、state仍为needs_review及canControl；若变化，保留草稿并明确原因，避免把备注交给下一批。原有后端校验仍是权威。这是未来前端防错增强，不改变close_review接口。

## 4. 上下文和事件联动规则

1. **运行上下文**：App壳仅创建一个Gateway/useConsole，拥有session、锁、快照、pending、uncertain和调度。页面组件只读props/emit动作，不另建控制实例。
2. **查看上下文**：用可恢复的view、record、inspectTab、selectedTarget、selectedEvent、imageKind表示显示；只读选择不能改变active.batch_id。选中的历史批次与当前受控批次视觉区分。
3. **URL**：`/?view=records&search=…&state=…&anomaly=true&page=…&record=…`；运行/检查使用同一根路径query。实现时校验枚举和ID，支持前进后退；保持原`?demo=1`分流，demo URL永不静默转真实。已有`/monitor`、`/records`兼容映射到对应视图。
4. **不进URL/跨页缓存**：token、session、完整原控制请求、检查备注、控制角色不进入查看URL。原请求仍走现有sessionStorage专用机制；显示偏好不能恢复权限。
5. **详情返回**：记录列表保持筛选、页码、滚动、焦点；放大单独保存来源和kind，关闭回详情；关详情回原行。新批次/新scan使相关选择失效时，明确清除，不套用旧对象。
6. **同帧约束**：图像、候选、模型/标定和图像空间一起绑定scan_id。若轮询带来新scan，不能让旧候选盖新图；用户正在看固定证据时允许固定本帧，旁边写“有新扫描，返回最新”，不暂停控制或相机。
7. **目标关联**：target_id筛事件；command_id与scan_id辅助追踪。仅当scan_id恰是latest_scan才可直接显示现有完整元数据。旧scan首阶段仅编号；后续可按A11独立读取图片，无元数据时不复用latest_scan。
8. **共享组件**：BatchDetails、ScanEvidence、DeviceReadiness、TargetResults统一呈现字段，避免把新布局变成三份业务规则。记录与作业都保持四项完整计数。

## 5. 分阶段实施计划（尚未执行）

不创建本轮实现分支或提交。未来启动实施时依仓库规则取得分支/提交授权；这份设计不替代Git审批。硬件验收串行进行，UI兼容改造不需要先碰设备或改后端。单阶段应形成可回退的显示变更，不把未来缺失接口塞入同一次提交。

| 阶段与优先级 | 目标/交付 | 涉及实际文件与拟新增组件（后者尚不存在） | 接口依赖 | 主要风险与回归 |
| --- | --- | --- | --- | --- |
| P0 本次设计 | 固定F/A清单、两方案、数据限制与视觉基线 | 仅本目录7份md | 无调用 | 人工核对34功能及全部端点，审查新方案无虚构能力 |
| P1 最高：应用壳/全局状态/导航 | 单份状态跨视图保持；query导航；全局异常与会话 | 改`W/src/components/ConsoleApp.vue`、`W/src/App.vue`；拟增`WorkbenchShell.vue`、`GlobalStatusBar.vue`、`useViewContext.ts` | A00–A02/A06–A10保持 | 重挂载产生重复心跳/身份，丢未决请求；控制与生命周期测试优先 |
| P2 高：任务连续工作区 | 准备/运行/处置同位置，稳定目标/控制，辅助区重分组 | ConsoleApp/BatchAssistant/TargetList/ResultTable/BatchProgress；拟增`SortingWorkspace.vue`、`BatchPreparation.vue`、`TaskControlPanel.vue`、`EventTimeline.vue` | A02/A05，原domain/canControl保留 | 把目标与候选混淆、停止误称急停、unknown计数错误；状态全组合回归 |
| P3 高：统一容器与检查 | 五设备抽屉/检查页，图像候选邻接，详情不被放大覆盖 | ImageViewer/SceneView/ConsoleDialog；拟增`InspectionWorkspace.vue`、`DeviceReadiness.vue`、`ScanEvidence.vue`、`ImageLightbox.vue` | A02/A04/A11；不调Scan或Motion | 图像空间、迟到响应、内存/Blob回收、焦点；F17–F20/F34回归 |
| P4 中：记录上下文 | 筛选/分页URL保持，列表详情分栏，完整异常追踪 | HistoryView；拟增`BatchDetails.vue`；复用目标/事件/图像组件 | A03/A04/A11 | 只筛当前页、改日期边界、历史选择改变active；筛选返回与来源测试 |
| P5 中：统一视觉/响应式 | 对照现CSS和项目Token，重排而非整体缩字 | `W/src/styles.css`、useViewportScale；所有显示组件 | 无新增 | 与已批准固定缩放存在设计差异；先确认方案，再执行宽度/缩放/键盘/对比检查 |
| P6 可选：证据可视化增强 | 同帧SVG高亮、旧scan独立图片证据 | ScanEvidence/ImageViewer；必要时单独只读图片加载composable | 已有bbox及A11 | 不得为旧scan伪造元数据，原图不叠校正框；不通过则退回文字/图片，不影响旧功能 |
| 单独立项，非本次兼容改造 | 三维实际回读、连续视频、手动运动/参数、全库统计/系统日志 | 需先定义数据与授权边界；不列为UI现有完成项 | 缺少必要契约或验收 | 不搭空按钮、不模拟生产数据，先相关成员审查再进入实现 |

阶段P1–P5可以继续复用当前Vue/原生HTML/Lucide，不要求安装新库。优先采用保留调用的组件提取，后改布局；每阶段仍可访问原monitor/records和demo入口，避免一次性替换导致兼容性难核对。无需修改`http_api.py`、`ros_web.py`、公共msg/srv/action、控制逻辑或数据库schema。

## 6. 验收案例与功能覆盖

现有 `W/tests/domain.test.ts`、`http.test.ts`、`console.test.ts` 是业务边界基础；扩展测试针对新上下文和易出错行为，不为颜色或静态容器写镜像测试。

| 案例 | 操作与预期结果 | 覆盖功能 |
| --- | --- | --- |
| T01 配置/模式 | 缺配、坏JSON、接口失败均不可控制；demo=1只用DemoGateway，URL切换保持显式示例且无后端请求 | F01、F33 |
| T02 会话/多标签 | 读者不续租；显式claim；第二页不能重复控制；活动批次不可release；普通LAN HTTP无Web Locks时独立身份 | F02–F05 |
| T03 跨视图全局状态 | 当前控制页进入记录/检查只保留一个心跳/轮询源；断线、待核对、needs_review在所有视图可见；pagehide/pageshow与卸载仍清理 | F05/F06/F12/F13 |
| T04 准备校验 | 0色/重复色/已有活跃批次/设备未就绪不启动；1–4合法颜色、摆放原文和设备原因可发现；一次提交 | F08–F11 |
| T05 在途和超时 | 延迟正常POST不被提前resolve；丢响应只GET原请求，not_found后必要resolve，不重新POST control；接受后等同批快照 | F11–F14 |
| T06 停止/人工关闭 | running停止可为stopping；不立即填满进度；needs_review现场勾选+备注才close_review；批次变化不误提交；原失败/unknown保留 | F12/F15/F25 |
| T07 目标/事件语义 | 六种目标状态，四项零值，重复target/event去重、乱序事件、一次复查说明、无phase不猜；循环阶段非前序成功 | F15/F16/F21–F23 |
| T08 图像边界 | 同scan切原/标注、不同空间/尺寸、空OK、三种错误、MIME/解码/尺寸错误、丢迟到图/Blob释放；无数据三维仅空态 | F17/F19/F20/F32 |
| T09 详情/放大/收起 | 最近/任务/记录三个入口开同一批详情；放大退出回原详情和焦点；收起辅助仍能重开且控制/异常不丢 | F07/F18/F24/F31/F34 |
| T10 历史全部查询 | 编号、上海日期边界/非法范围、六状态、异常含关闭后unknown、纯skipped口径、4条分页/总数；错误与空态分别呈现 | F26–F30 |
| T11 URL与返回 | 直接打开/query、旧monitor/records、刷新、前进后退、切视图保留条件；无token/备注进入URL；record选择不影响当前控制批次 | F02/F07/F24/F26–F30/F33 |
| T12 图像候选增强 | 多个同色候选保留；同帧校正图高亮正确；缩放/留白/越界半开框；原图及旧scan无元数据时不绘框 | F17/F19/F20 |
| T13 视觉可用性 | 1440/1280/1024/窄屏、200%缩放、纯键盘、长编号、reduced-motion、状态对比、弹窗焦点返回、消息不过量播报 | F06/F10/F15/F18/F25/F31/F34 |

表中T为未来验收案例，不是本次已通过测试。接口层继续保留 `B/test/test_backend_http.py` 中Origin/Bearer、原请求核对、心跳失效、历史可用、图片一致性与非HTML错误等既有检查；显示重构不能删这些测试来换取通过。

### 实施后的命令与环境

1. 在`W`使用项目指定Node/npm运行`npm test`、`npm run typecheck`、`npm run build`；只在授权的实现工作树产生构建输出，不提交dist/node_modules。
2. 针对新导航/容器增加浏览器行为检查。`scripts/verify-integration.js`会真实提交启动，**仅对隔离的受控软件替身**，不要指向实体服务。旧`verify-http.js`固定响应已过时，不能单独作为当前契约验收。
3. 真后端兼容检查使用测试专用库/图像目录，验证原请求和状态路径；不读取修改用户已有运行库。演示截图与软件替身证据清楚标注，不能充当真实设备数据。
4. 需要ROS、Atlas或实体行为验收时依仓库硬件流程串行，由现场人员确认环境、标定和动作范围；本设计不增加实体指令，也不据软件通过宣称投放正确。

### 可回退与完成定义

按显示模块逐阶段落地，在相同Gateway/domain下保留稳定入口；每阶段记录F清单通过情况与截图，失败退回该阶段布局变更而不回滚控制/协议。若后续新增依赖，应单独评估Vue兼容、许可和包体，锁定版本，不夹带进首阶段。

完成条件是F01–F34全部有明确入口且回归通过、A清单去重端点/字段/语义不变、新导航刷新返回可用、错误与未知不会被视觉掩盖、键盘/响应式/对比检查有证据。设备真实性与正确投放验收单独报告；本次方案文档不代表这些条件已达到。
