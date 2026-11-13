# 前端 HTTP 接入边界

日期：2026-11-05。此文件记录正式 Vue 工程的消费要求与待后端对接方案，不冻结公共接口，不表示 FastAPI 已实现。已有依据为需求报告、ADR-0001、生成的 BatchControl／BatchStatus／SessionHeartbeat 及 Issue #24。HTTP 地址仍由 Web 与协调负责人核对后配置；前端不会把 ROS 服务名当作浏览器 URL。

## 目录与权威边界

工程位于 `remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web/`。前端通过 `ConsoleGateway` 消费完整状态、历史、批次详情与控制结果。`domain.ts` 定义完整类型，`api/decode.ts` 对实际响应做运行时校验。Vue 使用普通文本绑定，不将服务端文本作为 HTML 插入。

协调继续持有任务状态并唯一写入运行数据库；Web 查询和转发，不写运行记录，不直连舵机或扫描。前端的新消费结构需要后端聚合现有来源，不要求修改 ROS 消息。缺少字段时明确返回缺失或错误，不以当前版本补造历史元数据。

## 请求映射

运行配置为 `console-config.json`，`routes` 默认 `null`。配置启用后，五个键均必须为完整的同源 HTTP 地址或同源路径。浏览器使用 Cookie 的同源凭据策略，不在配置和源码存令牌。后端应按实际部署确认会话认证、防跨站请求和控制授权，不以浏览器本地锁作为信任边界。

| 配置键 | 方法与请求 | 当前前端预期响应 |
| --- | --- | --- |
| `snapshot` | GET；已有会话时附 `X-Control-Session`，无会话时由后端判断可获得的身份，不自动抢占已有控制会话 | `Snapshot`：当前批次或 null、五项就绪及采样时间／现场说明、服务端确认的会话身份与过期时间、心跳间隔 |
| `history` | GET；`search/from/to/state/anomaly/page/page_size`；日期范围按操作浏览器当地日历日期解释，起止日均包含 | `HistoryPage`：items、total、page、page_size；批次开始时间倒序 |
| `batch` | GET；`batch_id` | 对应编号的完整 `Batch`；不存在明确报错，不返回其他批次 |
| `control` | POST JSON；沿用 `action/expected_colors/batch_id/session_id/review_note` | `accepted/batch_id/state/reason`；拒绝提供原因，接受提供实际编号与状态 |
| `heartbeat` | POST JSON；`batch_id/session_id`，只来自实际控制页活动 | `accepted/reason`；服务端再次核对归属，不由后端自行续期 |

响应为直接 JSON 对象，不带额外包装。该映射尚待负责人接受；可以修改 HTTP 适配器适配最终协议，但不得改变公共字段的业务含义。默认配置不会对示意路径发送请求。API 错误须返回 JSON，图片错误不能回退为 index.html。

## 完整状态所需内容

- `Batch` 包含 batch_id、state、expected_colors、started_at、updated_at、phase、action_detail、reason、review_note、has_anomaly、targets、events、latest_scan。批次只使用既有六态，不能把目标 unknown 作为批次状态。
- `Target` 包含稳定 target_id、color、state、reason、scan_id／command_id、可空 recheck_count。从未检出的预期目标仍保留，候选不能替代目标。目标不重复，最终结果按编号统计。
- `Scan` 包含 scan_id、captured_at、既有扫描四态、reason、模型／标定版本、全部 detections、original／annotated 图像元数据。两类图可以为空，分别记录 url、width、height、image_space_id。候选的像素框为整数半开区间，分数在 [0,1]，同色多个候选保留。
- `BatchEvent` 包含既有追溯字段和带时区 occurred_at；按 event_id 去重，再按时间倒序显示，不能用事件条数累计目标数量。
- `Readiness` 的相机、推理、机械臂、标定、存储五项必须齐全；ready 为 true 时五项都就绪，并有真实 checked_at。现场摆放说明必须来自经验证的配置。
- `Session` 包含服务端 session_id、controller／reader 身份、expires_at 和 heartbeat_interval_ms。刷新先查询归属，第二页不自动接管；只读不续期。浏览器不会生成代表服务端授权的会话编号。

时间均带 ISO 8601 时区。版本缺失用 null，不自动替换成当前版本；原图与标注图使用各自空间和尺寸。服务端必须检查请求与图像引用所属扫描的关联，不能靠图片文件名推断。

## 超时、停止与恢复

控制请求没有自动重试。网络、超时、错误类型或格式不明均视为结果待核对，保留本地标记并禁用新控制。收到明确拒绝才显示拒绝原因并允许后续合法操作。收到接受结果后仍等待对应批次快照确认，不能把传输成功改写为批次已停止。

HTTP 请求关联、超时启动找回与安全解除待核对标记仍为 I1–I3 的缺口。当前只有“查询最新批次”不能证明哪条超时启动被接受，所以未知结果不会因一次查询成功自动清除。后端补齐请求标识与查询机制后再完善该流程。

失联时保留最后一次真实快照与图片并标明此前画面。新批次没有首次扫描时显示等待，禁止沿用上一批图像。历史查询或图片晚到不能覆盖当前查看对象。人工异常关闭仍要求现场确认与非空说明，关闭后保留失败／未知与原异常证据。

## 已实现与未验证

已提供 Vue 消费边界、响应检查、默认禁用的同源 HTTP 适配、独立演示模式与页面交互。真实 HTTP／ROS 集成、控制会话及请求关联、历史持久化、真实心跳失联策略、图片记录归属、FastAPI 静态安装与 Atlas 性能均未验证。当前软件检查结果不能代替 G3／G4 和实体验收。
