# 前端 HTTP 接入

正式 Vue 页面已在本地整合分支接入 FastAPI。前端通过 ConsoleGateway 读取状态、历史和图像，通过唯一协调器控制批次，不直接调 Scan、Motion 或舵机。完整软件启动见 [项目整合与运行](project-integration.md)，服务端完整协议见 [backend-api.md](backend-api.md)。

## 路径与身份

`web/public/console-config.json` 已配置以下同源路径。生产构建将它复制到 dist；缺失配置或真实 API 错误不会切换成演示数据。

| 用途 | 路径 |
| --- | --- |
| 当前状态 | GET /api/v1/snapshot |
| 历史、单批次 | GET /api/v1/batches、/api/v1/batch?batch_id=... |
| 控制 | POST /api/v1/control |
| 心跳 | POST /api/v1/heartbeat |
| 页面身份 | GET /api/v1/session |
| 申请、释放 | POST /api/v1/session/claim、/release |
| 原请求 | GET /api/v1/control-requests/{request_id} |
| 收敛 | POST /api/v1/control-requests/{request_id}/resolve |

首次只取得 reader 身份，用户显式申请控制权。凭据保存在页面 sessionStorage，Bearer 发送，不进入 URL 或静态配置。POST 必须满足服务端同源与页面归属检查。页面本地 Web Locks 防止复制标签页共用身份续租，不替代服务端控制权。普通 HTTP 局域网没有 Web Locks 时，每个页面使用独立身份并显式申请，待核对页面不重新申请。

控制页在空闲时发送 batch_id 为空的心跳，有 running/stopping/needs_review 批次时带实际编号。只读页不续租。退出、卸载或进入往返缓存时停止调度并释放本地锁。重连查询角色，过期角色不能自动复活；恢复控制须显式申请。

## 结果和页面状态

控制请求生成随机 request_id，保留原始内容。明确拒绝展示原因；接受后等待同编号批次快照，不把 HTTP 成功当作动作成功。网络、超时或格式无法确认时禁用新控制，先查询原请求；not_found 才原样调用 resolve，不能重发 start。嵌套回执也核对 request_id。正常在途请求不会被轮询提前收敛；核对失败仍继续查询快照。

新批次编号出现后页面退出准备表单，显示权威运行监控；重新取得原请求决定后清除过时提示。未知动作保留 unknown，关闭异常不更改成成功。

快照包含完整 Batch/Target/Event/Scan、五项就绪和 Session。每色目标稳定存在，同色候选不合并。检测框接受有符号安全整数，半开区间；采集失败时间可为 null。reader 可无租约，controller 必须有合法租约和正心跳间隔。字段缺失报错，不制造正常状态。

原图与标注图按各自 scan_id、空间和尺寸读取同源 PNG；加载失败不替换其他图片。断线保留最后快照并标记此前画面。历史日期使用服务端默认 Asia/Shanghai，起止日期均包含；本轮没有新增浏览器时区自动转换。

## 验证边界

Vitest 覆盖请求关联、凭据、查询后收敛、不重发、正常在途竞态和核对失败后继续查询。真实 Vue/FastAPI/临时 SQLite/协调器浏览器检查另见 [整合验证](test-records/2026-11-13-project-integration.md)，设备均为受控替身。`?demo=1` 独立，不访问真实接口。历史浏览器拦截脚本仅作旧版页面检查，不能代替当前真实联通记录。

Atlas 静态资源部署、DDS 往返、真实模型/相机、设备动作及展示延迟指标仍待验证。未修改 CI/CD，既有 CI 不自动覆盖完整前端构建和软件闭环。
