# 当前系统分析与代码证据

## 1. 基线与证据索引

以下路径缩写仅用于阅读，均指当前工作区。代码引用以 `路径:行号` 标明审查位置，后续代码变更后须重新定位。

- `W` = `remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web`
- `B` = `remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/dofbot_sorting`
- `I` = `remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_info`

| 证据 | 实际位置 | 结论 |
| --- | --- | --- |
| E01 | `W/package.json:18`；`W/src/App.vue:9` | Vue 3、Vite、TypeScript、Lucide；无 Vue Router、Pinia、图表或三维运行依赖；启动创建 Gateway |
| E02 | `W/src/components/ConsoleApp.vue:74,151,267,341,520` | `page` 本地 ref 切换 monitor/history，左侧新建与最近三批，非真正路由 |
| E03 | `W/src/components/ConsoleApp.vue:376,439,533` | 准备颜色与摆放要求；五类设备细节、预期数量与颜色放在设备弹窗 |
| E04 | `W/src/composables/useConsole.ts:61,206,245,290,299,361` | 控制条件、申请/释放、心跳、轮询、控制、页面生命周期都由单一 composable 管理 |
| E05 | `W/src/api/http.ts:101,167,196,249,282,325` | 同源 HTTP、页面凭据、身份申请、请求核对和运行配置；未接 WebSocket |
| E06 | `W/src/components/BatchAssistant.vue:17,47,80,125` | 任务/识别/事件互斥 Tab；候选、结果、最新两事件、全部事件及批次详情 |
| E07 | `W/src/components/ImageViewer.vue:38,133,164,204,235` | 按 scan_id 读取、校验图片；原图/标注图、放大、图像信息；三维只显示空态 |
| E08 | `W/src/components/BatchProgress.vue:6,13,19,45` | 真实目标终态比例、四个 phase；未知不计已结束，断线不动画 |
| E09 | `W/src/components/HistoryView.vue:17,38,63,79,93,176` | 编号、日期、状态、异常、4 条分页；组件局部筛选，卸载失去状态 |
| E10 | `W/src/components/ConsoleApp.vue:84,147,170,187,581,644` | 设备/详情/人工关闭/放大共用一个 dialogType；放大覆盖详情上下文 |
| E11 | `W/src/domain.ts:1,8,17,51,72,95,110,161,172`；`W/src/api/decode.ts:70,110,177` | 业务枚举、数据字段、校验、计数和只读回读预留 |
| E12 | `W/src/composables/useViewportScale.ts:3,9,17`；`W/src/components/ConsoleApp.vue:233` | 以 1440 为设计宽，`zoom=窗口宽/1440`，不进行断点重排 |
| E13 | `B/http_api.py:128,144,150,165,173,196,200,204,210,218,225` | 实际 HTTP 路径、查询/控制与图片边界；静态仅允许根、monitor、records 与指定资源 |
| E14 | `B/storage.py:66,70,86,99,118` | Web 只读聚合目标、事件和 latest_scan；历史稳定排序/分页；不返回扫描元数据全集 |
| E15 | `B/ros_web.py:1,34,40`；`B/ros_client.py:29`；`B/ros_coordinator.py:25` | Web 的 RosGateway 仅有协调相关服务；扫描与 Motion 属协调链路 |

本次实际读取了上述前端页面、API、类型、composable、显示组件和对应后端路由/聚合逻辑，也核对了 `Scan.srv`、`Detection.msg`、视觉契约、需求第六节及 ADR-0001。旧 [接口审查](../frontend-interface-review.md) 记载的是较早未接入阶段；判断现状以当前源码及 [2026-11-13 整合记录](../test-records/2026-11-13-project-integration.md) 为准。

## 2. 当前信息架构

```mermaid
flowchart TD
    A[App: 配置与 Gateway] --> C[ConsoleApp]
    C --> N[左侧: 新建批次 / 最近三批]
    C --> M[运行监控]
    C --> H[历史记录]
    M --> P[准备: 颜色 / 摆放 / 启动]
    M --> R[运行: 批次 / 进度 / 阶段 / 停止]
    R --> V[图像: 标注 / 原图 / 三维空态]
    R --> T[辅助区: 任务 / 识别 / 事件]
    H --> Q[筛选 / 分页]
    N --> D[批次详情弹窗]
    T --> D
    Q --> D
    M --> E[设备弹窗 / 人工关闭弹窗]
    V --> Z[图像放大弹窗]
    D --> Z
```

不是多个技术模块对应多个网页：视觉、定位、执行、存储已经被协调层封装。不能按 ROS 包再拆出四个一级导航。

## 3. 数据流与更新责任

```mermaid
flowchart LR
    CFG[console-config.json] --> GW[HttpGateway + decode]
    GW --> UC[useConsole: 单份快照与控制状态]
    UC --> UI[ConsoleApp 与显示组件]
    UI -->|显式动作| UC
    UC -->|控制 / 心跳 / 原请求核对| GW
    GW <-->|同源 HTTP| API[FastAPI]
    API -->|只读查询| DB[SQLite 与图像档案]
    API <-->|ROS Service| CO[任务协调]
    CO -->|唯一写入方| DB
    CO --> VS[Scan Service: 视觉独占相机]
    CO --> MO[Motion Action 与运动学]
```

- `useConsole` 的 shallowRef 保存快照；computed 派生 active、canControl；不靠组件自创设备就绪。默认配置轮询 1000ms、请求超时 6000ms，属于配置值，不能由此宣称 F3 展示 P95 达标。
- 主快照与最近批次查询分别调度；每次轮询还刷新最近三批。历史视图独立查询并以序号丢弃迟到响应。未来应减少重复显示和冗余查询，但不先改变契约。
- 显示组件主要通过 props/emit 传递数据；`watch` 负责图片变化、批次切换、筛选、心跳条件等；没有全局事件总线。浏览器事件只有 pagehide/pageshow、resize 等生命周期用途。
- 页面隐藏/恢复和卸载管理轮询、锁及心跳。只读角色不发控制心跳；**当前持有控制权的页面进入历史后仍可能继续心跳**，不能把“历史视图”直接等同于“只读会话”。
- 真实图片通过 URL 获取，检查同源、MIME、解码与尺寸，创建和回收 Blob URL；原始与标注空间可以不同。`SceneView` 的 SVG 为显式 demo 图像，不是正式视觉数据。
- 无浏览器 WebSocket、ROSLIB、直连 Scan 或舵机调用。后端 `RosGateway` 不含 Scan/Motion 客户端。UI 只能提出批次操作。

## 4. 能力完成度

| 层级 | 当前证据与适用判断 |
| --- | --- |
| 已有前端与 HTTP 调用 | 准备/启动/停止/人工关闭，控制权，心跳，原请求查询收敛，快照，图片与版本，目标结果/事件，历史筛选分页 |
| 已有软件验证记录 | 2026-11-13 记录 Vue 27 项测试和受控替身 FastAPI 浏览器验证；这是既有记录，本次未重跑，不能替代 ROS/设备验证 |
| 局部实现 | 机械臂三维切换和 `JointReadback` 类型存在；没有回读获取或实际三维渲染。历史能看 latest_scan；事件关联更多扫描，但未形成完整扫描浏览器 |
| 后端存在、前端未消费的字段 | `ended_at`、`revision`、事件 `garbage_class`、扫描 `requested_at` 等在聚合响应中；目前 domain/decode 未保留。任何新耗时/修订显示都需先扩展前端适配并验证，不可假设已有页面能力 |
| 未发现已接入入口 | 手动关节/夹爪控制、轨迹编辑、参数写入、标定编辑、独立拍照、连续视频、暂停恢复、全库统计、系统进程日志查询、导出/删除记录、真实关节与温度/负载回读 |
| 设备证明不足 | 定位/运动实现存在不等于现场毫米定位和抓放已验收；当前实测标定、Atlas、真实 OM、关节与投放效果仍以联调证据为准 |

三类用户场景中，日常分拣和运行记录直接成立；“设备控制与调试”当前只支持检查设备就绪、识别证据、动作阶段及事件。方案称为**设备与视觉检查**，避免出现无接口的手动运动按钮。系统日志也不能用批次事件冒名替代。

## 5. 核心路径及实际问题

| 问题 | 代码证据 | 对用户的影响 | 设计处理 |
| --- | --- | --- | --- |
| 跨视图的当前异常消失 | E02，监控中的 notice 在 `ConsoleApp.vue:341–519`，历史在其外 | 历史仍可浏览、控制心跳仍可能存在，却看不到断线/needs_review/待核对 | 全局状态带和可展开异常，返回当前作业入口 |
| 准备与阻塞原因分开 | E03 | 启动禁用时要打开设备弹窗再返回，按钮原因不完整 | 准备区同屏显示缺少控制权、设备阻塞及摆放要求；设备详情仍可展开 |
| 任务、候选、事件互斥 | E06 | 为核对“为何跳过/未知”，需要 Tab → 目标折叠 → 事件 → 图像信息反复定位 | 稳定目标摘要；选目标筛同批事件；图像邻近同帧候选 |
| 关联号存在但难以沿线追踪 | E06/E10/E11 | scan_id/command_id 是文本，事件与图像不联动 | 用编号关联证据；缺少扫描元数据时明确只支持图片读取，不伪造元数据 |
| 详情被放大覆盖 | E10，`zoom()` 改 dialogType，closeDialog 置空 | 关闭放大回不到刚才详情，需要重新打开；筛选页未切换时仍在，但详情滚动上下文丢失 | 保持详情侧区，独立图像放大层；关闭回原焦点/滚动 |
| 历史条件无法保持/分享 | E02/E09 | 切走后卸载重建，筛选、页码丢失；刷新回 monitor | URL 表达视图、筛选、record；会话状态留在应用壳中 |
| 运行中无常驻设备原因 | E03 | 总“就绪”标签掩盖具体阻塞；跨历史更不可见 | 全局连接/批次/控制状态，具体五设备在检查区和详情抽屉 |
| 整体缩放损害可读性 | E12；CSS 使用 11/12/14px | 1024 宽时 14px 约缩为 10px，11px 约为 7.8px；这只是缩放数学推断，尚未做用户测量 | 提议改布局断点，不随窗口缩字体；这是对既有固定缩放设计的待批准变更 |
| 三维入口有外观、无数据 | E07/E11 | 容易误以为可看真实机械臂 | 保留同级可发现入口及“暂无关节数据”，说明只读，不播放伪姿态 |
| 重复信息没有主次 | E06/E07/E10 | 版本分散在识别、图像信息、详情；结果多处出现 | 统一一份证据呈现组件；画面只显示当前相关信息，详情保留全部字段 |

这里没有证据支持“页面数量越少效率越高”。真正要减少的是证据查找与上下文恢复成本。

### 可访问性与交互核对摘录

使用项目 `web-design-guidelines` Skill，核对 [Vercel 官方规则](https://raw.githubusercontent.com/vercel-labs/web-interface-guidelines/main/command.md)，将结果结合工业控制约束解释：

- `W/src/components/ConsoleApp.vue:279`：视图导航用 button 且无 URL 状态；提议使用可链接的导航并保持浏览器返回。
- `W/src/components/ConsoleApp.vue:233`：整体 zoom 使文本随窗缩小；提议响应式重排，保留缩放与键盘可用性。
- `W/src/components/ConsoleApp.vue:649`：关闭异常过程若取消/误关，应保留当次输入草稿；提交时重新核对 active batch，不能将备注带给其他批次。
- `W/src/components/HistoryView.vue:17`：筛选没有 URL/父级持有；应保持查询状态。
- 已有优点：CSS 提供 focus-visible；ConsoleDialog 使用原生 dialog；图片有 alt/尺寸；BatchProgress 有可访问值并尊重 reduced-motion。后续不能用新组件退化这些能力。

Vercel 的通用“提交前保持可点”等规则不能覆盖本项目设备/角色/状态的控制禁用约束。本文不是完整 WCAG 实测审计，也没有声明符合 ISA/ISO 认证。
