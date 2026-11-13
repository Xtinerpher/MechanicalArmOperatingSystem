# 机械臂分拣工作台

Vue 3 浅色前端，包含批次准备、运行监控、原图与标注图查看、目标与事件、设备详情、异常关闭和历史查询。依据已批准预览及 [Issue #24](https://github.com/Xtinerpher/MechanicalArmOperatingSystem/issues/24)。网页的“动作完成”表示执行序列结束，实际正确投放由现场人员另行记录。

## 运行

在本目录使用固定的 Node 22.16.0 / npm 10.9.2：

```bash
npm ci
npm test
npm run build
npm run preview -- --port 4173 --strictPort
```

当前电脑没有该版本时，可通过 npm 的项目临时工具执行，不安装全局依赖：

```bash
npx --yes --package node@22.16.0 --package npm@10.9.2 -c "npm ci"
npx --yes --package node@22.16.0 --package npm@10.9.2 -c "npm test"
npx --yes --package node@22.16.0 --package npm@10.9.2 -c "npm run build"
npx --yes --package node@22.16.0 --package npm@10.9.2 -c "npm run preview -- --port 4173 --strictPort"
```

浏览器打开 `http://127.0.0.1:4173/`。默认真实模式读取 `console-config.json`；没有接口配置时显示设备状态待确认，并禁止控制。它不会自动回退示例。

本地交互演示为 `http://127.0.0.1:4173/?demo=1`。顶部统一标识“示例数据”，可以切换运行、准备、停止中、异常与断线等场景。示例只在浏览器内运行，不调用 FastAPI、ROS、相机、SQLite 或机械臂。演示缓存使用单独的 `sorting-demo-batch` 键，不被真实模式读取。开发时可用 `npm run dev`（默认端口 5173）。

## 设计与接入

- 以 1440 像素为设计坐标，随窗口宽度整体等比缩放；侧栏、主画面和辅助区不因窗口变窄改成上下布局。极窄窗口中的文字也会按比例缩小，当前主要面向电脑浏览器。
- 左侧导航与最近批次；中央识别画面优先，右侧任务／识别／事件可以收起。
- 批次编号下方显示细线处理进度：动作完成、失败、跳过计入已结束，未知结果保留待核对；停止不强制填满，断线保留灰色进度和页面连接提示。此进度不表示实际正确投放率。
- 进度下方显示观察、识别、定位、执行四阶段，当前阶段等待转圈，高亮随服务端阶段以 260 毫秒过渡移动；下一件返回观察。停止、断线、人工确认和终态关闭动画，阶段缺失时不猜测。系统减少动态效果时关闭动画，阶段文字照常更新。
- 异常与状态标签尺寸一致且同行。批次与任务数量表分别显示动作完成、失败、跳过、未知，保留零值。
- 预期件数、颜色与设备确认时间集中到设备详情；画面下方只显示当前动作与图像信息入口，采集时间在图像信息中查看。批次编号与详情时间不附加重复前缀。放大按钮只显示图标。
- 按 `scan_id` 查看同次原图与标注图。真实图片仅从同源读取，检查媒体格式、解码与尺寸；读取失败显示错误，不用其他图冒充。
- 三维切换只在主监控出现，最近批次和历史详情仅查看扫描图像；缺少真实关节数据时仅显示“暂无关节数据”。只读回读扩展类型为 `JointReadback`，本轮不绘制机械臂、不采集关节。

正式页面已接入 `/api/v1`，默认配置包含 snapshot、history、batch、control、heartbeat 五条同源路径。初始只读，用户申请控制权；凭据、request_id、原请求核对、心跳与页面生命周期见 [HTTP 接入说明](../../../../../../docs/frontend-http-adapter.md)。仅预览静态页面不能提供 API，完整软件服务见 [项目整合与运行](../../../../../../docs/project-integration.md)。

页面保存完整原请求，超时后查询或收敛，不重发启动。Web Locks 防复制标签页重复控制；普通 HTTP 局域网页面使用独立身份、显式申请控制权。协调器始终核对真正归属。退出时清理调度和锁；只读不续租，空闲控制页续租。

## 验证

```bash
npm test
npm run typecheck
npm run build
```

真实前后端验证：先按整合文档启动 `sorting_software`，再打开其页面并运行 `scripts/verify-integration.js`。脚本会向真实 FastAPI 提交一次启动，故意丢弃响应，再检查原请求查询、四件完成、两幅 PNG 和数据库历史。仅用于受控替身服务，不在真实设备执行。

```bash
npx --yes --package @playwright/cli playwright-cli -s=integration open http://127.0.0.1:8765/
npx --yes --package @playwright/cli playwright-cli -s=integration run-code --filename=scripts/verify-integration.js
```

日志及截图保存至运行命令所在目录的 `output/playwright/`。dist、node_modules 和本目录 output 不入 Git。当前测试与证据见 [整合验证记录](../../../../../../docs/test-records/2026-11-13-project-integration.md)。旧 verify-http.js 使用旧版固定响应，保留其历史来源，当前协议以新真实软件检查为准。verify-demo.js 用于独立演示。

本轮没有 Atlas、ROS 或实体动作验证。Node 用于开发和构建，Atlas 只需 FastAPI 与构建后的静态资源。CI/CD 未修改；完整前端与整合门禁仍需另行接入。
