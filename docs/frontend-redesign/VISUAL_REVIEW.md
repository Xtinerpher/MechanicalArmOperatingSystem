# 第二阶段视觉与交互验收

日期：2026-11-20。检查对象为实际构建后的Vue页面。截图分为 **Demo**、**隔离HTTP协议夹具**、**真实软件服务+synthetic设备替身** 三类，均不是实体机械臂画面。没有用模拟图代替生产图片错误。

截图与JSON结果位于前端`output/redesign/`，该目录不入Git。下列链接指向当前工作区实际文件；重新运行`web/scripts/verify-redesign.mjs`可生成Demo/夹具证据，真实软件联调需使用全新临时库。

## 1. 采用的视觉体系

使用[项目设计系统](../../design-knowledge/project-guidelines/DESIGN_SYSTEM.md)与[Token](../../design-knowledge/project-guidelines/DESIGN_TOKENS.json)的背景/表面/文字/边界/状态颜色，统一8px面板圆角、6px控件圆角、4px空间基准，沿用系统中文字体及Lucide。根据预览反馈，正文和关键操作现为16px、说明14–15px，阶段与关键操作目标44px高，不随窗口等比缩小。

模块参考遵循[设计矩阵](DESIGN_REFERENCE_MATRIX.md)：Fluent/Linear的任务导航、Carbon/Ant的数据与反馈、Foxglove/Rerun的图像与属性邻接。参考是组织方法，页面最终只用一套项目CSS及原生Vue组件，不嵌入不同品牌主题。

全局状态带和稳定任务列形成操作主轴；识别图按自身比例contain，目标/主控邻接；事件置于下方；候选可在图像邻近展开或进入完整检查环境。无需用大指标卡、渐变、装饰三维或模拟波形填空白。

## 2. 关键场景截图

路径前缀为`../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/`。

| 场景 | 实际截图 | 检查结论 |
| --- | --- | --- |
| 准备 | [Demo准备](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-ready.png) | 颜色/类别、摆放、设备、预期数量与启动同区；无图时说明尚无扫描，不放假设备画面 |
| 运行1440 | [Demo运行](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-running-1440.png) | 192px导航、观察/任务约65:35，原进度/阶段与目标结果保留，停止可在全局或任务区访问 |
| 停止中 | [Demo停止中](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-stopping.png) | 说明等待当前动作，阶段不继续动画；没有恢复或物理急停暗示 |
| 断线 | [Demo断线](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-offline.png) | 全局连接异常，旧画面/状态标明此前，设备待确认、进度灰化、控制禁用 |
| 原请求待核对 | [隔离HTTP待核对](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/isolated-http-uncertain.png) | 未知结果保持持久提示；可查询而不重发原动作 |
| 接受待快照 | [隔离HTTP接受](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/isolated-http-accepted.png) | 回执与业务状态分开，等待时禁止重复启动 |
| needs_review | [Demo异常](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-review.png) | 异常原因/影响/检查关闭与目标证据同上下文 |
| 人工关闭弹窗 | [Demo确认](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-review-dialog.png) | 明确批次及保留原异常，现场勾选与必填备注；键盘焦点在模态内 |
| 含跳过结束 | [Demo结果](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-finished.png) | 四项结果含零值，不把跳过合为成功 |
| 动作全部完成 | [真实软件联调详情](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/software-completed-detail.png) | 从真实测试库读取四色动作完成、事件和PNG；顶部注明设备为替身 |
| 设备检查 | [Demo设备](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-devices.png) | 五设备状态、原因及确认时间集中；不伪造遥测拓扑 |
| 视觉检查 | [Demo证据](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-inspection.png) | 图片与全部候选同屏，版本与扫描编号可见；候选选择只查看属性 |
| 历史及详情 | [Demo列表详情](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-records-detail.png) | 列表筛选与详情并存，结果/异常/事件/最新扫描保留；查看按钮不挤成竖排 |
| 放大 | [Demo放大](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-image-expanded.png) | 放大独立模态，Escape返回原详情及原按钮焦点，URL选择不丢失 |

截图采集前先将视口滚动到顶部，再恢复原滚动，避免fullPage截图把sticky栏错置到页面中段。早期failure/p4/p5探查截图不是最终验收图。

## 3. 宽度、键盘与动态

| 检查 | 证据 | 结果 |
| --- | --- | --- |
| 1440、1280、1024px | `demo-running-1440/1280/1024.png` | 浏览器断言无整页横向溢出，主操作字体至少14px；1024仍保留可读任务列 |
| 768、390px | `demo-running-768/390.png` | 导航可显式展开，切区自动收起；观察/任务/事件纵向，表格局部横滚 |
| 200%等效 | `demo-zoom-200-equivalent.png` | 1440×900对应720×450 CSS视口，无整页横向溢出；不使用缩小字体的zoom |
| 工具栏实际200% | headless Edge快捷键探查无效（innerWidth、devicePixelRatio均不变） | **未验证**，不能把等效视口称为已操作浏览器工具栏200% |
| 跳至工作区/焦点外框 | 浏览器键盘Tab/Enter断言 | 可达且焦点进入main；可见外框至少2px |
| 弹窗与返回 | 浏览器多次Tab/Escape及activeElement断言 | 人工关闭模态限制焦点；放大关闭回原按钮；同批取消备注保留 |
| 动态 | reduced-motion媒体模拟 | 阶段等待animationName为none，业务文字照常更新 |
| 动态全局栏高度 | ResizeObserver仅测自身尺寸，设置scroll-padding/margin | 焦点滚动避让连接/异常条；不引入轮询或设备状态推断 |

窄屏全局区域采用正常文档流，避免高告警条占满小视口；三个工作区均保留相同全局内容。停止不因辅助区收起而消失，窄屏顶部和任务区均有原流程停止入口。

## 4. 实际颜色配对计算

计算sRGB相对亮度与对比度，不仅列出Token值。结果记录于`contrast-results.json`。

| 文字/背景 | 对比度 |
| --- | --- |
| 主文字`#17212B` / `#F5F7F9` | 15.17:1 |
| 次文字`#526170` / 白 | 6.36:1 |
| 白 / 主按钮`#1769AA` | 5.77:1 |
| 完成文字`#247A48` / `#EDF7F0` | 4.85:1 |
| 警告文字`#9A6200` / `#FFF7E8` | 4.79:1 |
| 故障文字`#B4232E` / `#FDF0F1` | 5.87:1 |
| 未知文字`#667480` / 白 | 4.80:1 |

七组均达到所测普通文字4.5:1目标。物体四色与状态配色分开，并有颜色/类别及结果文字。这里不声称所有交互、禁用透明度、非文本边界、辅助技术和现场屏幕均已通过完整WCAG审计；相关准则来源见[第一阶段矩阵](DESIGN_REFERENCE_MATRIX.md)。

## 5. 仍需验证的内容

- 工具栏真实200%、Windows高DPI/现场屏幕、屏幕阅读器与真实操作者任务完成效率。
- 真实设备异常时序、相机空间/标定来源、数据新鲜度及动作停止策略的现场证据。
- 真实关节三维、视频、全库统计没有接入；保留明确空态与能力边界。P6高亮和旧扫描独立查看没有实施。

代码与软件用例未发现遗留功能回归失败，真实设备尚未验收。视觉目标已从换色推进到任务区域、证据关系、跨区状态和上下文恢复，未来现场测量仍可能需要调整信息密度。

## 6. 预览反馈复验

最新浏览器报告为70条断言通过。追加[阶段查看截图](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-phase-recognizing.png)和[799px布局](../../remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/output/redesign/demo-running-799.png)：四阶段均可点击/键盘查看说明和已有事件，所选阶段描边与实际执行阶段底色分别显示；不会跳转执行阶段。已复验1440/1280/1024/799/768/390px无整页横向溢出，主操作字体至少16px。颜色配对不变。
