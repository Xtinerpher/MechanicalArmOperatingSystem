# Web 后端与 SQLite 联调说明（Issue #26）

本实现提供 FastAPI 查询服务、协调器侧控制决策与存储模块，以及两者之间的 ROS 网关。
设计来源是 [Issue #26](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/issues/26)
和 [ADR 0001](adr/0001-atlas-runtime-and-task-state.md)。代码位于
`remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/`。

当前在本地整合分支，`BatchCoordinator` 已接入同一 Store、控制锁和完整 Scan/Motion 调度；Vue 已对接本文会话与请求协议。单独启动旧 `coordinator` 仍不执行完整调度，保持未就绪。真实设备、Atlas 与 DDS 尚未验证。完整软件启动及目标端候选命令见 [项目整合与运行](project-integration.md)。

## 控制与查询基础入口

本节的独立 coordinator 用于协议排查；完整批次使用 sorting_coordinator，二者不能指向同一库同时运行。


以下命令在仓库根目录、已激活的 Atlas ROS 2 Humble Python 环境中执行。
`artifacts/backend` 是新建的运行目录示例，禁止把命令指向已有生产库做初始化。

```bash
export PYTHONPATH="$PWD/remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting${PYTHONPATH:+:$PYTHONPATH}"
mkdir -p artifacts/backend/images
python3 -m dofbot_sorting.backend_cli init-db \
  --database artifacts/backend/records.sqlite
python3 -m dofbot_sorting.backend_cli coordinator \
  --database artifacts/backend/records.sqlite
```

在另一个使用同一 ROS domain、已 source 同一工作空间的终端启动 Web 服务：
先在部署环境设置 `SORTING_PAGE_SECRET`，使用至少 32 字节的随机值并持久保管，
Web 重启时使用同一个值。可用 `python3 -c 'import secrets; print(secrets.token_hex(32))'`
生成一次后存入部署环境；不要提交到 Git、放入 URL 或写入日志。

```bash
export PYTHONPATH="$PWD/remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting${PYTHONPATH:+:$PYTHONPATH}"
python3 -m dofbot_sorting.backend_cli serve \
  --database artifacts/backend/records.sqlite \
  --image-root artifacts/backend/images \
  --host 127.0.0.1 --port 8000 \
  --allowed-origin http://127.0.0.1:8000
```

接口文档在 `http://127.0.0.1:8000/docs`。生产部署时由 Atlas 的同源入口提供页面；
按实际访问地址设置 `--allowed-origin`，需要多个可信入口时重复该参数。
如需一起提供构建后的 Vue 页面，再指定 `--static-root <web/dist的绝对路径>`。
前端启动时读取同源 `/console-config.json`；部署时将该文件放在 static_root 根目录。
后端按文件内容返回 `application/json`，成功和缺失响应均带 `Cache-Control: no-store`。
文件缺失时返回 JSON 404，不回退到页面；其他任意根目录文件不会因此开放。
整合版本的配置已指向本文五条 API 路径，页面已接入凭据、控制权、请求收敛和 DTO。单独的静态预览不提供 API。
HTTP 进程固定单 worker，禁止 reload、多 worker 或并行启动多个 HTTP 实例。
不启用跨域 CORS；开发服务器应把 `/api` 代理到此服务。

Windows 无 ROS 时可设置 `$env:PYTHONPATH` 为上述包目录，执行初始化和纯 Python 测试；
`serve` 的真实网关启动需要 ROS，缺失时会明确失败，不会切换成模拟模式。

## 安装与 ROS 接口重建

Python 3.10+；SQLite 使用标准库。HTTP 的固定依赖在包内 `requirements-web.txt`：

```bash
python3 -m pip install -r remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/requirements-web.txt
cd remote-robotic-arm/RobotArm/ros2_dofbot_ws
source /opt/ros/humble/setup.bash
colcon build --symlink-install --packages-select dofbot_info dofbot_sorting
source install/setup.bash
ros2 run dofbot_sorting sorting_backend --help
```

`BatchControl` 新增请求及响应 `request_id`、响应 `error_code`。
新增 `DeviceReadiness` 消息及 `ControlRequestStatus`、`ControlRequestResolve`、
`ControlSession`、`RuntimeReadiness` 服务。**全部调用方和服务端必须一起重建**，不可混用旧生成类型。
原有 `sorting_substitute` 仍是内存契约夹具，虽然回传 `request_id`，但不提供这里的持久化保障。
网关和协调器使用 `/sorting` 命名空间；Web 网关只有控制、会话、就绪、心跳和请求查询客户端。

## HTTP 约定

所有 `/api/` 响应 `Cache-Control: no-store`。查询直接读取 SQLite 的只读连接；
控制只经 ROS 转发给唯一协调器。Web 不订阅事件后另行落库，也不调用 Scan 或 Motion。

| 方法与路径（前缀 `/api/v1`） | 作用 |
| --- | --- |
| `GET /session` | 创建 reader 页面身份，返回 `session` 和 `page_token`；带原凭据则只查询身份 |
| `POST /session/claim`、`/session/release` | 显式申请、释放控制权 |
| `GET /snapshot` | 当前批次、就绪检查、当前页面角色 |
| `GET /batches` | 分页历史记录 |
| `GET /batch?batch_id=...` | 单个批次的目标、事件、最近扫描与图像信息 |
| `POST /control` | `start`、`stop`、`close_review` |
| `GET /control-requests/{request_id}` | 查询原请求的权威决定 |
| `POST /control-requests/{request_id}/resolve` | 原样提交待收敛请求内容，收敛未知请求，不重新执行已受理请求 |
| `POST /heartbeat` | 转发真实浏览器心跳 |
| `GET /images/{scan_id}/{original或annotated}` | 校验后返回 PNG |
| `GET /camera/preview` | 返回最近 JPEG 和 `X-Frame-Updated-At`，无新帧时为 503 |
| `GET /workbench/motion?batch_id=...` | 返回批次最近抓放目标、相符的执行计划和回读，没有目标时返回空值 |

角色相关接口、实时预览和三维数据查询携带 `Authorization: Bearer <page_token>`。
所有 POST 还要求 `Origin` 与配置完全匹配，正文 `session_id` 必须属于签名凭据。
历史和已归档图像可只读查询；这不是账户登录系统，网络访问范围由部署入口控制。
凭据保存在页面 `sessionStorage`，不放 URL、不写日志；复制标签页时前端应使用 Web Locks
防止共享 controller 身份。重启 Web 后使用同一签名密钥即可查询原请求；
更换密钥会使旧凭据失效，旧租约仍由协调器到期处理。协调器重启会撤销旧角色，不能借凭据复活租约。
测试工厂不提供 page_secret 时仅使用临时密钥；正式 CLI 强制要求配置密钥，不使用默认密钥。

启动正文示例：

```json
{
  "request_id": "start-20261106-001",
  "session_id": "replace-with-issued-session-id",
  "action": "start",
  "expected_colors": ["red", "green"]
}
```

示例中的 session_id 必须替换为接口返回的真实身份，request_id 由浏览器生成且保留。标识满足
`[A-Za-z0-9][A-Za-z0-9_.-]{0,127}`。启动颜色为四色中的 1–4 个，不能重复。数组顺序是首次抓放尝试顺序；
`stop` 要求 `batch_id`；`close_review` 还要求非空、最多 500 字的 `review_note`。
多余字段和不适用于当前操作的字段返回 422。

正常业务决定返回 `accepted, request_id, batch_id, state, reason`；业务拒绝是 409、`accepted:false`。
错误体包含 `code, reason, request_id`，请求冲突 409 同样带 `accepted:false`。
403 表示凭据或请求归属错误，422 参数错误，404 资源缺失，503 依赖不可用，504 有界等待超时。
API、图像、静态资源不存在时不会返回 SPA HTML；只有 `/`、`/monitor`、`/records` 使用页面回退。

### 请求超时与会话

相同 `request_id` 和规范化内容返回第一次的持久化决定，批次后来停止也不会改变原决定。
颜色及其顺序都参与请求核对。对于相同 ID，内容或顺序发生变化时返回 409 `request_conflict`。跨页面查询原请求返回 403。
`start` 的决定、批次、全部预期目标和事件在同一事务中提交；停止、异常关闭也与决定原子提交。

超时、断线、503/504 或 `resolution:not_found` 均不能证明请求没被执行。
浏览器保留原 ID，先查询；仍不明确时向 `/resolve` 提交**原始内容**。
收敛与受理持同一锁和写事务：已受理时返回旧决定，未受理时先永久保存拒绝记录，阻断迟到请求。
`pending`、`unknown`、`not_found` 的 `result` 均为 null，界面不能据此自动新建启动请求。

只有显式 claim 获得 controller。查询、重复 claim、HTTP 轮询均不续期；
只有真实浏览器 POST 心跳续期，空闲时 `batch_id:""`，有未结束批次时必须带其 ID。
租约采用协调器进程的单调时钟；默认租期 10 秒、建议心跳 2000ms，可配置，尚未在 Atlas 调优。
过期身份不能复活；活动批次不能被新页面直接接管。租约丢失后停止选择新目标，
已提交动作等待结果，发送状态不确定时进入 `needs_review`。

### 查询与 DTO

历史参数：`search, from, to, timezone, state, anomaly, page, page_size`。
`search` 为去首尾空格的 batch_id 字面子串，`%`、`_` 无通配含义。
`from/to` 是包含首尾日的 ISO 日期，以 IANA 时区（默认 `Asia/Shanghai`）转换成 UTC 半开范围，
按批次 `started_at` 筛选。固定排序 `started_at DESC, batch_id DESC`；默认 20 条，最多 50 条。
`total` 与嵌套目标、事件、扫描在同一只读事务内读取；并发提交不会拼接出半个新版本。
`anomaly` 表示曾进入需人工确认或出现 failed/unknown，普通 skipped 本身不算异常。

DTO 以 PR #25 的 Batch/Target/Scan/Event/Readiness/Session 为基础，新增：
批次 `ended_at, revision`，扫描 `requested_at`，可空的真实 `captured_at`，每个设备的 `checked_at`。
批次查询不等于最新设备状态；ROS 就绪证据有独立时间戳。
框坐标保留有符号安全整数（±(2^53−1)），不同同色候选不会合并或裁剪。
`MotionStatus=completed` 只表示**动作完成不代表实际正确投放**；数据库不提供实际投放结果录入功能。

## SQLite 与协调器接入

八张逻辑表：

| 表 | 保存内容 |
| --- | --- |
| `batches` | 批次状态、阶段、期望颜色、时刻、异常标记、版本 |
| `targets` | 启动时预分配的每色预期目标、结果、一次复检及关联 ID |
| `scans` | 请求/拍摄时刻、结果、原始元数据、两幅图各自的图像空间 |
| `detections` | 每次扫描的全部候选和原始有符号框 |
| `motions` | 参数、prepared/sending/submitted/terminal、反馈及终态 |
| `events` | 唯一事件 ID、稳定顺序和批次内关联外键 |
| `control_requests` | 原始规范化请求及不变的受理/拒绝决定 |
| `control_sessions` | 页面角色、进程 epoch、心跳与撤销记录 |

`schema.sql` 版本 1，显式离线 create-only，存在文件即拒绝，服务启动不建库、不升级、不清理。
初始化中途失败也会保留文件供排查；确认后人工处理，不能直接重试覆盖。
升级现有数据库尚无实现，不能把此命令当成迁移命令。
每个连接启用外键、1000ms busy_timeout；写入 WAL + FULL，`BEGIN IMMEDIATE`。
部分唯一索引保证仅一个未结束批次、一个有效 controller、一个未终结动作。
writer_lock 阻止同一库启动第二个协调器进程；生产集成也必须使用它。

整合协调器持有同一个 `CoordinatorControl.lock` 串行处理调度与控制，
在选择新任务前调用 `tick()` 检查租约，并使用同一个 Store；禁止另建数据库写入方。
注入 `probe` 时返回 camera/inference/arm/calibration/storage 五项实际检查，
每项包含 `id, ready, checked_at, reason`，并给出总体 `checked_at` 和实测摆放限制 `placement_instructions`。
默认只接受 5 秒内的检查；不能把固定 true 或模拟检查放进实际运行适配器。

| 存储接口 | 协调器责任 |
| --- | --- |
| `set_phase` | 保存 observing/recognizing/locating/executing |
| `reserve_scan` → `archive_scan` | 调 Scan 前保存请求时刻，返回后验证归档；返回 false 必须停止调度 |
| `record_recheck`、`skip_target` | 记录一次复检；正常跳过须在复检后并记录原因 |
| `prepare_motion` → `motion_stage(sending)` | **sending 提交成功后**才允许实际调用动作接口 |
| `motion_stage(submitted)` | 收到受理确认后保存；终态可能更早到达，调用方应处理该顺序 |
| `motion_feedback`、`motion_result` | 保存关联命令的反馈/终态；结果不明确用 unknown，不能用 skipped |
| `finish_batch` | 全部预期目标终结且无未完成请求后显式结束批次 |

实际 Motion 的有界等待和发送窗口由完整协调器接入；Web 进程不承担这个职责。
写操作的 SQLite/文件系统错误会锁定 Store，后续写入和 sending 均拒绝，需检查并重启；
只读历史与已提交控制决定仍能查询。控制节点同样锁定故障状态。
重启时撤销旧页面角色，保留已知终态；prepared 不重发，sending/submitted 归 unknown，
未发送目标记 skipped，未结束批次进入 needs_review。只有人工检查后可 close_review，保留异常目标结果。

### 图像证据

读取 PR #23 的 `<image_root>/<scan_id>/original.png, annotated.png, scan.json`。
归档时比对 ROS 回复的 ID、状态、候选、模型、图像引用和原因；
不比对 `timings_ms`，因为 PR #23 回复包含元数据写耗时而归档不包含。
原图尺寸/空间取归档 `configuration.raw_size/raw_image_space`，
标注图取归档 `configuration.image_size/image_space`，并校验 calibration_version。
HTTP 返回前再比对已提交的完整元数据、PNG 格式/尺寸与内容摘要；缺失 404、损坏或变更 500。
路径必须处于配置根目录，不接受用户文件路径或跨根目录软链接；大小上限 PNG 32MiB、元数据 1MiB。
证据缺失或冲突记 IMAGE_SAVE_ERROR 并进入 needs_review，不能当成空场景成功。

`config_sha256` 是 PR #23 对原始配置文件字节的摘要。这里只保留，不声称能从解析后的 JSON
重算验证它；如需验证该摘要，仍需视觉端保留原始配置文件字节。
历史缺失的捕获时刻、标定和空间不套用当前配置。获取失败的 captured_at 为 null，
requested_at 始终由协调器发起扫描时保存。

## 测试与已知验证边界

仓库根目录：

```bash
python3 -m pip install -r requirements-backend-test.txt
python3 -m unittest discover -s tests -p test_backend.py -v
python3 scripts/ci/fast_checks.py
```

测试使用临时真实 SQLite、FastAPI TestClient、真实 PNG、无设备控制夹具，
覆盖原子回滚/故障锁定、请求竞争与收敛、租约、重启、历史筛选、WAL 快照及文件证据。
网关测试检查等待上限、过载、关闭和不重试；另有实际生成类型与 DDS 的 Humble 集成测试。
没有 HTTP 测试依赖时该模块明确 skip，不代表 HTTP 已通过；CI 依赖安装仍由 Issue #11 接入。

本次开发环境为 Windows/Python 3.13，缺少 ROS 2、Docker 与 WSL：
ROS 集成测试已加入但未运行，Atlas 资源、设备就绪、租约参数和物理分拣尚未验证。
现有全仓库工作流测试还依赖 Linux 的 fcntl 与可执行 shebang；Windows 上的相关失败
应在 Linux CI 复验，不能解释为已完成全部 CI。
本次不修改 CI/CD、不执行已有库升级，也不提供任何硬件验收结论。

2026-11-06 静态配置修复验证：Windows / Python 3.12.14，安装仓库锁定的后端测试依赖后，
执行上述 `unittest` 命令，38 项中 37 项通过，1 项因缺少 ROS 2 及生成接口而跳过。
新增 HTTP 回归覆盖配置文件的 JSON 内容、类型、禁止缓存、文件更新后重新读取及缺失错误；
同时验证已有但未允许的根目录文件仍返回 JSON 404。修复前新增测试分别复现 404 和缺少缓存头。
该结果来自 FastAPI TestClient 与临时真实 SQLite，不代表浏览器、Humble、Atlas 或实体联调通过。

测试入口为包内发现过程创建独立的 `unittest.TestLoader`，保留测试名称筛选，
避免 Python 3.10 的嵌套发现改变外层目录、导致后续 workflow 测试发现中断。
本地执行 `python -m unittest discover -s tests -p 'test_backend*.py' -v`，
包括该入口的同级测试回归在内共 39 项，38 项通过、1 项 ROS 集成跳过。
Python 3.10 全仓库执行结果以 PR #27 的对应提交 CI 为准。

## 来源与接口增量

视觉归档按 PR #23 固定提交 `3fc97bd5ce204361da3119b0d4ec496f4975b8a2` 的
`vision.py, vision_config.py, images.py` 适配；DTO 参考 PR #25 固定提交
`0ef4a4fc20e09d86a9a1ff3e76f97cfe162ba7e6`。
Issue #26 是设计提案，本实现不代表团队已冻结所有接口。
需要前后端与协调器一起确认的增量包括页面凭据 bootstrap、空闲心跳、上述 DTO 新字段、
ROS 请求收敛/会话/就绪服务及 `error_code`（用于区分协议冲突与不确定的依赖失败）。
