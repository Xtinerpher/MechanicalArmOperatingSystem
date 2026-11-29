# 机械臂分拣工作台

Vue 3 浅色前端，包含分拣作业、设备与视觉检查、运行记录三个工作区。批次准备、监控、目标与事件、原图与标注图、设备详情和人工异常关闭围绕同一控制会话组织。网页的“动作完成”表示执行序列结束，实际正确投放由现场人员另行记录。第二阶段改造及功能回归见 [实施报告](../../../../../../docs/frontend-redesign/IMPLEMENTATION_REPORT.md)。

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

## 离线语音

语音使用 sherpa-onnx WebAssembly（浏览器封装 `@sherpaw/asr` 0.3.0）与中文流式 Zipformer 14M INT8。声音由演示电脑的浏览器采集和识别，工作台只提交现有批次控制请求。

从源码构建语音版、把模型随静态文件部署到 Atlas，以及操作电脑的接入步骤见 [语音工作台运行前准备](../../../../../../docs/voice-workbench-preparation.md)。

## 设计与接入

- 桌面采用约 192px 导航和接近 65:35 的观察/任务区；1024–1279px 调整列宽，1024px 以下纵向重排，保留字体与控件尺寸。取消整页等比缩放，主要面向电脑操作。
- 全局持续呈现连接、控制身份、当前批次与异常。准备区域集中颜色、摆放和设备阻塞；目标、候选和关联事件有明确入口。收起辅助信息仍可停止和重新展开。
- 根路径 Query 使用 `/?view=run|inspect|records`，兼容 `/monitor`、`/records` 和 `?demo=1`。记录的搜索、日期、状态、异常、页码及详情可刷新/前进后退恢复；查看选择不改变受控批次。
- 历史详情与图像放大使用独立上下文；关闭放大返回详情及原焦点。人工关闭捕获原批次并在提交前重新核对状态、权限，取消后保留同批草稿。
- 批次编号下方显示细线处理进度：动作完成、失败、跳过计入已结束，未知结果保留待核对；停止不强制填满，断线保留灰色进度和页面连接提示。此进度不表示实际正确投放率。
- 进度下方显示观察、识别、定位、执行四阶段，当前阶段等待转圈，高亮随服务端阶段以 260 毫秒过渡移动；下一件返回观察。停止、断线、人工确认和终态关闭动画，阶段缺失时不猜测。系统减少动态效果时关闭动画，阶段文字照常更新。
- 四阶段可点击或用键盘选择，查看阶段说明与已有事件；查看选择和服务端实际阶段分别显示，不发送阶段切换或机械臂动作。正文及操作为16px，辅助文字14–15px。
- 异常与状态标签尺寸一致且同行。批次与任务数量表分别显示动作完成、失败、跳过、未知，保留零值。
- 预期件数、颜色与设备确认时间集中到设备详情；画面下方只显示当前动作与图像信息入口，采集时间在图像信息中查看。批次编号与详情时间不附加重复前缀。放大按钮只显示图标。
- 按 `scan_id` 查看同次原图与标注图。真实图片仅从同源读取，检查媒体格式、解码与尺寸；读取失败显示错误，不用其他图冒充。
- 执行页中央提供识别画面、实时相机和机械臂三维。扫描候选、现有任务信息和记录继续独立展示；三维数据使用现有只读接口。示例模式的三维标注为「示例动作」或「示例姿态」。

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

日志及截图保存至运行命令所在目录的 `output/playwright/`。dist、node_modules 和本目录 output 不入 Git。既有整合证据见 [整合验证记录](../../../../../../docs/test-records/2026-11-13-project-integration.md)。旧 verify-http.js、verify-demo.js 保留历史来源，页面选择器以本轮重构脚本为准；没有删除既有业务断言。

本轮完整浏览器回归可运行：

```bash
npm run build
npm install --prefix output/browser-tools playwright --no-audit --no-fund
node scripts/verify-redesign.mjs
```

该脚本使用已安装 Edge 的无界面模式，临时静态服务仅绑定本机随机端口；Demo 与浏览器拦截的 HTTP 测试夹具完全隔离于设备，拒绝非测试源请求。结果与截图保存在 `output/redesign/`。测试工具不是产品运行依赖。200%覆盖为720×450等效CSS视口，工具栏实际200%仍须手动复验；详见 [视觉验收](../../../../../../docs/frontend-redesign/VISUAL_REVIEW.md)。

本轮没有 Atlas、ROS 或实体动作验证。Node 用于开发和构建，Atlas 只需 FastAPI 与构建后的静态资源。CI/CD 未修改；完整前端与整合门禁仍需另行接入。
