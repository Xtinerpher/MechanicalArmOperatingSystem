# 功能与设计规范匹配矩阵

研究日期：2026-11-20。与 [功能保留表](FUNCTION_INTERFACE_MAP.md) 共用 F01–F34，覆盖已实现功能与已有三维预留入口。表内均为本项目的设计判断；产品具备某能力不代表本项目已接入该能力。

## 1. 资料来源与可信度

### 本地优先检索

实际读取项目 Skill：`.agents/skills/robotics-workbench-design/SKILL.md`、`.agents/skills/ui-ux-pro-max/SKILL.md`、`.agents/skills/web-design-guidelines/SKILL.md`，以及 [OFFLINE_INDEX](../../design-knowledge/OFFLINE_INDEX.md) 下的设计系统、布局、交互、告警、可视化、组件和标准摘要。

`F:/Skill/awesome-design-md/design-md/` 实际枚举有 **71份 DESIGN.md**，README 徽章为73，本文按磁盘文件计数。筛选按“任务导航、监控、表格、故障证据、技术信息”而非按品牌热度。对相关候选读取定义/布局与组件相关段落，不声称逐份验证了71套规范的全部条款。

| 候选及实际本地路径 | 性质与筛选结论 |
| --- | --- |
| [Linear](<F:/Skill/awesome-design-md/design-md/linear.app/DESIGN.md>) | 明确为深色营销画布分析。仅作紧凑视觉参考；任务导航、过滤采用下方官方产品文档交叉核对，不照搬暗底/品牌紫 |
| [Vercel](<F:/Skill/awesome-design-md/design-md/vercel/DESIGN.md>) | 灵感分析，含营销渐变/大字号和示例应用组件。只借克制边界与技术信息排版，排除 Hero/渐变 |
| [IBM](<F:/Skill/awesome-design-md/design-md/ibm/DESIGN.md>) | 企业营销视觉分析，不能当Carbon组件规范；正式表格/状态参考以官方Carbon为准 |
| [Airtable](<F:/Skill/awesome-design-md/design-md/airtable/DESIGN.md>) | 营销画布及品牌色，不适合作为工业控制主规范；不采用彩色大卡片 |
| [PostHog](<F:/Skill/awesome-design-md/design-md/posthog/DESIGN.md>) | 数据产品相关候选，但其品牌表达不能解决本项目数据缺口；不据此增加分析大屏 |
| [Sentry](<F:/Skill/awesome-design-md/design-md/sentry/DESIGN.md>) | 文件实际自称“Sentri-inspired”，为营销风格解释；不作为故障处理流程权威，不照搬紫色/插画 |
| [Supabase](<F:/Skill/awesome-design-md/design-md/supabase/DESIGN.md>) | 技术产品中性表面可参考；品牌绿不转为本系统普通主按钮，避免与设备正常状态混淆 |
| [Raycast](<F:/Skill/awesome-design-md/design-md/raycast/DESIGN.md>) | 命令面板风格不适合作为控制主入口；不把停止/异常处理藏入命令搜索 |
| 其余集合 | 旅游、消费、电商、汽车、媒体和模型服务等营销模板没有更好的任务/控制适配证据，未采用；不因套数多而混入样式 |

UI/UX Pro Max 检索了 `robotics industrial monitoring workbench --design-system`，按契约缩小为 `industrial control dashboard --design-system` 重试，仍给出 Hero/CTA 模式，**不采用该结果**。Vue栈检索 `state composables focus --stack vue` 命中生命周期与composable建议，适配现有架构。全局设计采用项目已有Token及真实任务分析，而非保存不匹配的自动生成设计系统。

### 规范 / 产品案例 / 实现工具分别记录

以下官方页面本次已在线核对；不依赖需要IBMid登录的Carbon MCP。旧的Carbon、Fluent、Rerun部分入口已跳转或不可访问，表中列出成功访问的替代页面。ISA仅核对公开入口，不使用受限全文，也不作标准认证声明。

| 代号 | 类别 | 官方资源 | 在本项目承担的职责 |
| --- | --- | --- | --- |
| S1 | 组件规范 | [Carbon Data table](https://www.carbondesignsystem.com/building-blocks/core/components/data-table/guidelines) | 表格层级、工具条与渐进展开；不引入React组件 |
| S2 | 组件规范 | [Ant Table](https://ant.design/components/table/)、[Ant Form](https://ant.design/components/form/) | 查询、分页、表单校验/结果反馈；不照搬全部后台菜单 |
| S3 | 导航规范 | [Fluent 2 Nav](https://fluent2.microsoft.design/components/web/react/core/nav/usage) | 简短、任务导向导航及有限层级；React实现只作行为参考 |
| S4 | 可访问性规范 | [WCAG 2.2](https://www.w3.org/TR/WCAG22/) | 对比、键盘、焦点、状态文字和目标尺寸验收 |
| S5 | 工业背景入口 | [ISA-101](https://www.isa.org/standards-and-publications/isa-standards/isa-101-standards)；[项目标准摘要](../../design-knowledge/standards/README.md) | 仅为背景索引；具体状态、流程停止和人工检查规则以项目契约/ADR为依据 |
| S6 | Web交互指导 | [Vercel Web Interface Guidelines](https://raw.githubusercontent.com/vercel-labs/web-interface-guidelines/main/command.md) | URL状态、焦点、图片和异步反馈；必须服从设备控制前置条件 |
| P1 | 机器人产品案例 | [Foxglove Image panel](https://docs.foxglove.dev/docs/visualization/panels/image) | 图像邻近标注与检查上下文；不引入其遥控/参数/主题等未接入能力 |
| P2 | 机器人产品案例 | [Rerun Viewer](https://rerun.io/docs/getting-started/configure-the-viewer/navigating-the-viewer) | 观察视图与选中信息分区、布局容器；不照搬蓝图编辑/时间回放 |
| P3 | 工作流产品案例 | [Linear Custom Views](https://linear.app/docs/custom-views) | 过滤形成可持续的查看上下文；仅保存现有查看条件，不添加团队权限/共享后台 |
| C1 | Vue实现候选 | [Reka UI Dialog](https://reka-ui.com/docs/components/dialog) | 无样式、焦点管理等能力；仅当原生dialog无法满足抽屉层级时评估，未安装 |
| C2 | Vue实现候选 | [TanStack Vue Quick Start](https://tanstack.com/table/latest/docs/framework/vue/quick-start) | 复杂表格的无样式状态引擎；目前小表先复用原生table，未安装；当前latest是v9，不能复制v8示例API |
| C3 | 图表实现候选 | [Apache ECharts](https://echarts.apache.org/handbook/en/get-started/) | 将来有明确数据口径时的图表；当前四目标不需要引入，未安装 |
| C4 | Vue工具候选 | [VueUse](https://github.com/vueuse/vueuse) | 若需统一媒体查询/本地显示偏好可评估；不能替换安全相关控制调度，未安装 |

不推荐直接接入 Foxglove/Rerun SDK、ROSLIB、Carbon React、Ant React、Fluent React、React Three Fiber、React Flow 或整套SCADA。它们会引入与当前Vue/同源协调边界不匹配的运行成本。已有Lucide、原生HTML、Vue、CSS Grid及SVG足以完成首阶段。

## 2. 功能与规范匹配矩阵

复杂度：低＝呈现重组；中＝跨组件联动/状态保持；高＝涉及控制/租约/原请求或图像空间的回归。容器选择代表新架构的具体操作方式。

| 当前功能 | 当前问题 | 建议整合方式 | 主要参考规范/产品 | 值得借鉴的设计方法 | 推荐组件或可视化方式 | 适用理由 | 实施复杂度 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| F01 配置与不可用态 | 错误只在监控呈现 | 全局阻塞说明+重新读取入口 | S6、项目契约 | 配置错误与设备故障分开解释 | 原生Alert区，不自动切示例 | 明确为什么不可控制，避免用假数据掩盖失败 | 中 |
| F02 身份与角色 | 本地锁和服务端角色不易区分 | 全局会话文本及详情 | S3、S5/项目ADR | 固定操作权限上下文 | 文字徽标+小型说明面板 | 用户知道本页能否控制，不需要猜按钮含义 | 中 |
| F03 申请控制 | 与准备任务的关系弱 | 全局和准备区共享申请动作 | S2表单反馈、项目ADR | 明确前置条件与拒绝原因 | 按钮+行内结果 | 权限申请是任务第一步，但不能隐式接管 | 高 |
| F04 释放控制 | 仅条件出现、不易理解限制 | 会话菜单明确入口/不可用原因 | S3、项目契约 | 辅助操作与主任务分层 | 文字菜单项 | 保留发现性，减少空闲页面占用控制权 | 高 |
| F05 心跳与生命周期 | 页面看似无动作但仍持租约 | 全局显示本页控制和连接 | S5/项目ADR | 数据来源与控制责任可见 | 会话状态条；不做假心跳仪表 | 不能让路由切换重复续租或造成断控 | 高 |
| F06 连接与查询 | 历史看不到监控断线 | 全局连接/异常带 | S6、项目状态规范 | 保留旧数据但标待确认 | 文本+图形+重新查询 | 跨工作区一直能发现通信异常 | 中 |
| F07 最近批次 | 当前批次和历史详情容易混淆 | 保留左侧最近入口，开只读详情 | P3、S3 | 位置稳定与对象上下文 | 列表+详情侧区 | 快查不会改变控制对象 | 中 |
| F08 颜色/类别选择 | 与预期件数分离 | 准备区集中选色和数量 | S2 Form、S5/项目需求 | 标签、单位、约束就地显示 | 四个checkbox+颜色与类别文字 | 只有1–4目标，图形化足够，不能扩成自由任务编辑 | 低 |
| F09 摆放要求 | 与启动条件的关联不强 | 启动前就地查看原要求 | S5/项目契约 | 操作附近展示现场约束 | 说明列表/可折叠区 | 无法自动测得的条件交由操作者阅读，不做自动已检查 | 低 |
| F10 五设备/原因/预期信息 | 弹窗阻断观察、跨页丢失入口 | 全局摘要+设备抽屉+独立检查 | S5/项目规范、S1 | 总体状态→具体原因两级阅读 | 五行状态表/职责链示意 | 五项足够小，原因与动作一起可见优于仪表盘 | 中 |
| F11 启动 | 禁用原因需到别处查 | 准备区固定主操作与阻塞清单 | S2 Form、项目契约 | 提交中/拒绝/接受待确认分别反馈 | 普通表单+主按钮 | 不使用乐观running，不触发重复任务 | 高 |
| F12 停止 | 离开监控难找到 | 固定作业控制区+全局可展开同一停止入口 | S5/项目需求、ADR | 控制反馈持续可见 | 文字按钮+stopping状态 | 流程停止保持清晰，不用急停造型暗示物理制动 | 高 |
| F13 未决请求核对 | 一般错误文案难说明原请求 | 全局待核对卡，展开request_id和核对结果 | S6、项目HTTP契约 | 不确定性显式呈现与可追踪反馈 | 请求状态小时间线/编号详情 | 明确“查询/收敛”与“重新启动”的区别 | 高 |
| F14 接受等待快照 | 容易被误读为已执行 | 控制区显示接受/状态确认两步 | S2反馈、项目契约 | 回执与业务状态分开 | 两行文本状态 | 避免乐观成功与权威快照冲突 | 高 |
| F15 进度/阶段/批次 | 四阶段可能被误当固定成功步骤 | 编号下保留细线/四阶段 | P2、S5/项目前端规则 | 只高亮有依据的当前阶段 | 现有BatchProgress | 循环每件重新观察，不适合带成功勾的通用Steps | 中 |
| F16 动作说明 | 位于画面下，目标关联弱 | 保持画面旁并关联当前任务文字 | P1/P2 | 观察与动作解释相邻 | 小型状态行 | 无实际关节数据时文字比假模型更准确 | 低 |
| F17 原图/标注/图片状态 | 与候选分离，空间容易混淆 | 图像工具条+同帧候选区 | P1 | 图像与其标注证据一起阅读 | 复用ImageViewer/SceneView | 离散扫描足以检查识别；不需视频协议 | 高 |
| F18 放大 | 覆盖详情弹窗上下文 | 独立放大层 | C1行为、S4 | 关闭回到来源/原焦点 | 原生dialog优先 | 支持精看图片同时保留批次详情 | 中 |
| F19 图像信息 | 多处重复，时间与来源易混 | 一份证据组件用于图像和检查 | P1/P2 | 选中内容的属性邻接呈现 | dl/折叠信息区 | 原图/校正空间与版本是技术判断必需信息 | 中 |
| F20 候选列表 | 要切识别Tab，表格没有图像定位关系 | 检查区同屏，作业就近展开 | P1 | 列表选择仅高亮证据 | 原生table+可选SVG半开框 | 已有bbox/score/id足够；不需要节点图或可编辑框 | 高 |
| F21 目标与原因/复查 | 理由和事件分散 | 稳定目标区+选中目标的事件 | S1展开模式、P2 | 对象选择联动属性与证据 | details/列表+关联筛选 | target_id可靠；不凭颜色推断候选映射 | 中 |
| F22 四项计数 | 重复且易被包装为成功率 | 目标区摘要+记录行/详情复用 | S1、S2 | 维持并列口径、保留零值 | 原生表格/小条形+文字 | 4件最多，精确数值比环图占比更易读 | 低 |
| F23 最新/全部事件 | 互斥Tab内查原因成本高 | 底部可展开时间线，重要异常常驻 | P2布局、项目状态规范 | 时间/对象/原因可追踪 | ol时间线+过滤 | 有时间与事件id，足以呈现顺序；不足以连续回放 | 中 |
| F24 批次详情 | 弹窗长且被图像覆盖 | 最近/任务/历史共享详情侧区 | S1渐进展开、P2选中区 | 保留主列表上下文 | CSS Grid侧区/C1候选 | 无需再次跳页就能比较目标和扫描 | 中 |
| F25 人工关闭 | 证据与确认分开；关闭易误读修复 | 异常说明→现场检查→必填备注弹窗 | S5/项目需求、S2 Form | 影响明确、确认对象明确 | 专用表单，不加“恢复运行” | 只关闭批次，不将unknown变成功，不自动续跑 | 高 |
| F26 编号查询 | 切页丢条件 | 记录工具条+URL | S1/S2、P3 | 持续过滤上下文 | search input | 查询是全记录服务端过滤，不是本页文本查找 | 低 |
| F27 日期范围 | 时区与边界不显 | 记录日期控件及上海时区说明 | S2、S4 | 单位/范围/错误贴近输入 | 原生date、错误文字 | 已有后端时区能力，无需引入新日期库 | 中 |
| F28 状态筛选 | 六状态可能被新设计泛化 | 原枚举select | S2 | 有限选项避免增加无效状态 | 原生select | 契约固定，保持一对一映射 | 低 |
| F29 异常过滤 | 可能被新标签误合并跳过 | 记录“全部/异常”快捷条件 | S1/S2、P3 | 视图是过滤器而非第二套数据 | toggle+明确口径说明 | 关闭后的异常依旧能找到 | 中 |
| F30 分页/查询状态 | 4条一页，离开丢页 | 表格底部分页，保留查询/页码 | S1/S2、C2候选 | 服务器分页、加载/空/错分开 | 原生table与按钮优先 | 现在不需要虚拟列表；不能把当前页计成总统计 | 中 |
| F31 辅助区收起 | 可连同任务上下文一起失去 | 仅收起辅助内容，控制与异常稳定 | P2、S3 | 折叠释放观察面积，保留重开入口 | CSS Grid+明确切换按钮 | 满足画面优先，同时完整功能仍可发现 | 中 |
| F32 三维预留 | 看起来像完成能力 | 保留主监控切换、明确无回读 | P1/P2作为未来案例 | 真实性优先于装饰 | 空态+只读数据说明 | 无源数据不绘制机械臂，不安装三维依赖 | 低；未来高 |
| F33 演示与场景 | 新路由可能丢demo标志 | 独立示例标记和场景控件 | 项目隔离契约、S6 | 运行环境透明、缓存分离 | 保留DemoGateway，不新增真数据替身 | 不用示例填补真实后端错误 | 高 |
| F34 键盘/焦点/动效 | 新抽屉与全局状态可能打断操作 | 统一容器、焦点与状态播报 | S4、S6、C1 | 语义HTML、焦点返回、减少动态 | 原生dialog/details/button/table | 小型控制台可用基础HTML实现，不需混入品牌组件包 | 中 |

## 3. 为什么这些参考不能直接套皮

- Carbon/Ant 的表格可以指导记录工具条与展开层级；它们的排序、批量操作、编辑示例不能凭空赋予当前后端能力。
- Foxglove/Rerun 的价值是让数据与选中上下文邻接；本项目没有任意Topic、TF、视频或连续遥测，不复制完整可配置编辑器。
- Linear的过滤和紧凑组织适合记录检索；任务不能拖卡片改状态，阶段不能成为可编辑Kanban。
- Vercel的克制视觉只用于边界与排版；技术产品营销页的大标题、渐变与胶囊按钮不会帮助操作者发现异常。
- 工业操作要求由本项目业务规则落实：不确定时禁控、停止等待当前动作、现场检查再关闭。图形颜色和按钮外观不能替代这些规则。

补充案例Open-RMF/FUXA及shadcn/Tremor等在 [本地机器人资料](../../design-knowledge/robotics-references/README.md) 与 [组件评估](../../design-knowledge/components/README.md) 中已有索引。本次没有发现值得为单机械臂额外引入多机调度/SCADA/React组件栈的需求；这些只作后备参考，没有宣称完成在线源码或许可审计。
