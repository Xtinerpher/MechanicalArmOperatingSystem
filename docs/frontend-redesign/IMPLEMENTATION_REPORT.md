# 第二阶段实施记录

日期：2026-11-20。P1–P5 已完成代码实施与软件验证；P6候选框SVG高亮及旧扫描独立图片浏览未实施，不阻塞原功能。

## 基线与改动边界

本轮开始仍在当前工作区 `main`，HEAD为`0971b82ed7b2e21c4a3a526b80efac825cfd9746`。前端未发现相对第一阶段的业务改动；原有`.gitignore`、根AGENTS修改及未跟踪资料保留。没有新建/切换分支，没有提交、推送、重置，也没有覆盖旧工作树。

只改前端源码、浏览器检查脚本、前端README和本目录文档。`src/api/http.ts`、`gateway.ts`、`decode.ts`、`useConsole.ts`、package.json及lockfile与本轮开始时逐字节一致；后端、公共ROS接口、协调器、运动控制、CI/CD和已有运行数据库没有改动。图像加载器ImageViewer也按原字节保留，继续承担同源、MIME、解码、尺寸、迟到响应和Blob清理校验。

依赖安装使用已有缓存的Node **22.16.0** / npm **10.9.2**。项目运行依赖未增。Playwright与临时格式化工具仅在前端`output/browser-tools/`，生成物、测试数据库和截图留在忽略目录，不进入Git。

## IA与操作变化

| 原组织 | 实施结果 | 用途 |
| --- | --- | --- |
| monitor/history两个本地ref视图 | `/?view=run|inspect|records`，保留旧路径和demo参数 | 支持直达、刷新、浏览器前进后退 |
| 会话与异常分散在监控内 | 全局状态栏/异常区 | 进入检查和记录仍可看到连接、停止中、needs_review和原请求待核对 |
| 准备表单另开设备弹窗看原因 | 准备区同时显示颜色、类别、摆放、五设备、控制阻塞和显式申请/启动 | 无需退出准备查启动条件 |
| 任务/识别/事件互斥Tab | 稳定目标区、图像邻接候选、下部事件；选目标筛事件 | 保持操作对象与证据上下文 |
| 设备仅弹窗 | 非模态设备侧区 + 独立只读设备/视觉检查区 | 临时查原因或完整检查图像与候选 |
| 一个dialogType覆盖详情/放大/关闭 | 记录详情侧区、独立图像模态、独立人工关闭模态 | 放大退出后保留详情、滚动和焦点；关闭前重核原批次 |
| 历史局部筛选卸载丢失 | URL保存原服务端过滤/页码/record，保留跨区滚动 | 历史选择不会替换受控active |
| 1440整体zoom | CSS Grid断点重排、字体固定可读 | 窄屏继续访问全部控制与证据 |

新建在只读空闲页可进入本地准备草稿，控制申请仍需显式操作。start/stop/close_review仍由原canControl及后端判定，不因可查看草稿而取得设备权限。

## 实际组件职责

路径前缀`W = remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web`。

| 文件 | 职责 |
| --- | --- |
| `src/components/ConsoleApp.vue`（重组） | 单份useConsole所有者，协调工作区、原控制动作和独立查看容器 |
| `WorkbenchShell.vue`、`GlobalStatusBar.vue`（新增） | 导航/最近三批、会话/异常/停止；监听自身高度只用于焦点滚动避让，不参与设备状态 |
| `src/composables/useViewContext.ts`（新增） | Query解析白名单、视图导航、popstate、demo保留，凭据/备注不进入URL |
| `SortingWorkspace.vue`、`BatchPreparation.vue`、`TaskControlPanel.vue`（新增） | 连续任务工作区、准备条件、阶段对应主操作 |
| `DeviceReadiness.vue`（新增） | 当前五设备、原因、确认时间与预期目标，跨区复用 |
| `ScanEvidence.vue`、`DetectionCandidates.vue`、`InspectionWorkspace.vue`（新增） | 同帧图片/候选/属性邻接，候选只用于检查，不触发抓取 |
| `EventTimeline.vue`（新增） | 复用uniqueEvents，target_id筛选，最新两条及全部事件展开 |
| `BatchDetails.vue`、`src/composables/useBatchRecord.ts`（新增） | 只读详情、关联证据；独立加载、错误、迟到响应及编号核对 |
| `ReviewDialog.vue`（新增） | 捕获打开时批次，保留同批草稿，提交前重核ID/state/权限 |
| `ConsoleDialog.vue`（修改） | 唯一标题ID和焦点返回；保留原生dialog键盘行为 |
| `HistoryView.vue`（修改） | 受控查询状态与服务端分页，明确上海日期语义 |
| `TargetList.vue`、`SceneView.vue`（修改） | 目标关联事件入口、真实无图空态和陈旧标记 |
| `domain.ts`（修改） | 日期/时间展示明确Asia/Shanghai；枚举、控制载荷、计数语义保持 |
| `styles.css`（重构） | 项目Token、工作区布局、状态、浮层、断点及减少动态 |
| `tests/view-context.test.ts`、`batch-record.test.ts`（新增） | 查看状态解析/序列化、详情迟到/错ID、日期时区边界 |
| `scripts/verify-redesign.mjs`（新增） | 本地静态构建的Demo与隔离HTTP夹具浏览器验证、截图与对比度计算 |
| `scripts/verify-integration.js`（更新） | 调整新导航/计数表选择器；保留真实后端接受、一次POST、原请求查询、两图与历史断言 |

旧BatchAssistant和useViewportScale文件保留历史来源，但不再挂载/调用。原功能通过职责拆分后的组件实现，没有将旧页藏在不可达容器中。BatchProgress、ResultTable、原API与控制composable继续复用。

## 阶段与验证结果

- P1：应用壳、全局状态、Query基础；29项单测、类型检查、构建通过。
- P2：准备/运行/目标/事件重组；29项单测、类型检查、构建通过。
- P3：检查区及独立详情/放大/关闭；29项单测、类型检查、构建通过。
- P4/P5最终联合验证：**32项Vitest通过**，`npm run typecheck`、`npm run build`通过。既有27项业务测试保留；增加5项上下文/时间边界测试。
- 最终构建浏览器：**61条断言通过，0个未处理页面异常**。覆盖全部工作区、Query、焦点、宽度、原请求、多标签、心跳生命周期、四项结果相关操作与图片错误。
- 真实软件联调：**7条断言通过**，新临时库、真实Vue/FastAPI/SQLite/协调器、synthetic设备输入输出。故意丢弃启动响应，观察到**1次控制POST、1次原请求GET**，全部四色软件动作完成，原图/标注PNG解码及历史查询成功。最终批次`20f0c9ba0a8f45d2b487dc59e478d796`；Python 3.13.7。不是实体或物理仿真验证。

证据位于`W/output/redesign/`：`unit-tests.log`、`typecheck.log`、`build.log`、`browser-results.json`、`contrast-results.json`、`software-integration.json`、`software-backend.log`及各场景PNG。真实软件检查由该目录中的`software-check.mjs`调起既有verify-integration断言；测试服务只绑定本机随机端口，运行后停止，没有遗留本任务的软件服务。

早期浏览器尝试受沙箱启动/回环可达性限制，之后在经自动审核的隔离进程中验证；另修正了测试文本严格定位、事件批次编号不一致和VM缺少URL全局的问题。没有为通过测试降低前端校验。早期failure文件保留，最终结果以browser-results与software-integration为准。

## 视觉与遗留

实现采用项目Token，导航参考Fluent/Linear、数据表与反馈参考Carbon/Ant、证据邻接参考Foxglove/Rerun；来源仍由第一阶段矩阵追踪。实际视觉检查见[VISUAL_REVIEW.md](VISUAL_REVIEW.md)。

无界面Edge未响应浏览器工具栏缩放快捷键；已验证720×450的200%等效CSS视口，**真实工具栏200%需人工复验**。这项限制没有被写成已通过。

Atlas/Humble、真实模型/相机/标定、真实关节/失联时序与正确投放仍需现场验收。本轮未新增手动控制、视频、三维姿态、暂停恢复、全库统计或系统日志。P6框高亮/旧扫描元数据浏览继续独立规划，不伪造缺失数据。

## 2026-11-20 预览反馈调整

操作者在约799px宽的预览中反馈阶段无法选择、字号偏小。现将BatchProgress四个阶段改为键盘可达的查看按钮，新增PhaseInspector显示阶段说明及按真实event.phase过滤的已有事件。查看选择与实际phase高亮独立；没有事件时明确说明数据缺失，不推断阶段成功，也不发阶段切换或动作指令。关闭详情返回原阶段按钮焦点，切换批次清除查看选择。

正文/操作提升至16px，辅助文字14–15px，阶段按钮44px高；同步更新项目文字Token和设计系统。保持响应式重排，未使用全页缩放。

本次追加验证：32项单测、类型检查、构建通过；浏览器累计70条断言通过，0页面异常，新增四阶段点击/当前阶段不变/键盘与焦点/真实模式不发控制及799px布局检查。此前7条软件服务联调证据仍属于第二阶段原测试，没有将其写成本次重复执行。

## 预览文案精简

根据组员反馈，移除页面副标题、侧栏项目说明、设备检查的通用原理解释，以及按钮/候选下重复的操作说明；阶段详情改为简短主题和实际阶段，空态去除重复解释。动作完成含义移到计数列的悬停提示及可访问caption，日期筛选时区移到字段提示。设备检查改为单一状态表，保留摆放要求、设备原因、断线/未知、禁用原因和人工关闭确认。

只改呈现文案与相应布局，不改变状态、计数、控制或接口。32项单测、类型检查、构建和70条隔离浏览器断言通过，已检查运行与设备页截图。候选查看用例从检查说明文字改为验证实际选中编号/选中状态，没有移除行为验证。随后经用户授权提交至既有前端分支，沿用提交说明“优化了前端工作台布局”。
