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

仓库尚未提供冻结的 HTTP 路径、完整状态和会话查询。`src/domain.ts` 是前端消费模型，`src/api/gateway.ts` 是接入边界，详细要求见 [前端 HTTP 接入说明](../../../../../../docs/frontend-http-adapter.md)。这些类型和可配置请求映射是本轮待对接方案，不是已接受的公共 ROS 或后端接口。

在后端实现并核对契约前，保留 `public/console-config.json` 的 `routes: null`。确认后配置五个同源路径：`snapshot`、`history`、`batch`、`control`、`heartbeat`。生产构建会把配置复制到 `dist/console-config.json`，部署也可按后端实际映射替换此静态文件；配置不放凭据。设备就绪、批次与控制权始终由服务端核验。

控制请求不自动重发。结果未知时禁用进一步控制，并用 sessionStorage 保留待核对标记，刷新后也不会重放。收到明确接受结果仍等待对应服务端批次状态；没有请求关联机制时，未知控制结果不能靠一次“最新批次”查询自动解除。现场核对与后端补齐关联机制后才可恢复。

浏览器 Web Locks 只防止同源标签重复控制与续期，不替代服务端授权。只有取得本地锁且服务端确认控制身份、会话未过期的页面才发心跳；不支持 Web Locks 时保持只读。页面退出、进入往返缓存和组件卸载时清理调度与锁。心跳窗口由后端确认配置，前端不推定设备停止时间。

## 验证

```bash
npm test
npm run typecheck
npm run build
```

已安装 Playwright CLI 的环境可对实际生产构建执行浏览器检查，预先启动上面的 4173 本机服务：

```bash
npx --yes --package @playwright/cli playwright-cli -s=sorting-web open "http://127.0.0.1:4173/?demo=1" --headed
npx --yes --package @playwright/cli playwright-cli -s=sorting-web run-code --filename=scripts/verify-demo.js
npx --yes --package @playwright/cli playwright-cli -s=sorting-web run-code --filename=scripts/verify-http.js
```

检查日志和截图写在本目录 `output/playwright/`，它们不提交 Git。构建结果为 `dist/`，依赖为 `node_modules/`，均已忽略；源码与 `package-lock.json` 纳入版本管理。

两份浏览器脚本依次运行，不共用同一会话并发执行。HTTP 脚本仅拦截并提供固定响应，检查真实构建页面的请求、会话、超时和图片处理，不是 FastAPI 或设备联调。验证记录见 [2026-11-05 检查记录](../../../../../../docs/test-records/2026-11-05-web-console.md)。

当前 19 项单元检查、87 项演示浏览器检查和 33 项 HTTP 浏览器拦截检查通过。阶段检查同时验证实际动画运行、阶段过渡、停止静止和减少动态效果，窗口检查覆盖六种宽度及滚动条出现临界点的布局稳定性。

本轮未实现 FastAPI/ROS 桥接、SQLite 查询、真实会话关联或 Atlas 静态资源安装；未修改 CI/CD，现有 CI 未自动执行此前端构建。生产部署、候选来源与静态产物安装仍按团队 G4 任务推进。Node 仅用于开发与构建，Atlas 最终运行 FastAPI 和静态产物。停止本机预览服务即可结束本地运行；未创建或修改设备数据，没有实体动作需要回退。

进度区域只保留细线、四个阶段和动画，不显示“处理进度”、已结束数量或待核对汇总标签；数量仍在结果表和可访问说明中提供。
