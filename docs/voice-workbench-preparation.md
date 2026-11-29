# 语音工作台运行前准备

语音模型权重随完整的 `dist/` 一起放到 Atlas。构建电脑负责下载和打包，Atlas 的 FastAPI 负责提供静态文件，操作电脑的浏览器负责麦克风采集和离线识别。语音模型是中文 Zipformer 14M INT8。积木识别使用 Atlas 视觉节点原有的 OM 模型和标定配置，按现有现场流程准备。 [工作台现场试用](workbench-atlas.md)

## 1. 在构建电脑准备语音版

在一台能访问 npm 和模型源的电脑上切到 `codex/frontend-workbench-layout`，同步代码。以下命令在仓库根目录执行，适用于 PowerShell 或 Bash。项目指定 Node 22.16.0 和 npm 10.9.2。

```bash
git fetch origin
git switch codex/frontend-workbench-layout
git pull --ff-only origin codex/frontend-workbench-layout
git branch --show-current
git rev-parse --short HEAD
cd remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/web
node --version
npm --version
npm ci
npm run prepare:voice
npm run build
```

`prepare:voice` 从固定版本下载并校验模型文件，并复制锁定版本的 WebAssembly 运行文件。默认模型源不可达时，可改用 `npm run prepare:voice -- https://hf-mirror.com`。资源缓存位于 `public/voice/sherpa/`，Git 拉取不会生成该目录。重新构建时可复用已校验的模型文件。 [固定版本的中文模型](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23/tree/204ad334e2e683fd295359930cc16fc0432a23ac) · [Sherpaw 浏览器运行代码](https://github.com/sumimakito/sherpaw)

检查构建结果中有以下文件。请完整传输 `dist/`，保留各文件的相对路径。

```text
dist/
  index.html
  console-config.json
  assets/
  voice/
    microphone-worklet.js
    speech-worker.js
    sherpa/
      encoder-epoch-99-avg-1.int8.onnx
      decoder-epoch-99-avg-1.int8.onnx
      joiner-epoch-99-avg-1.int8.onnx
      tokens.txt
      runtime/
        index.js
        prebuilt/asr.wasm
```

## 2. 把完整前端构建目录传给 Atlas

以下 PowerShell 命令在构建电脑的前端目录中执行。使用已核实的 Atlas SSH 主机别名或 `用户@主机`。命令将构建目录放在独立的版本路径，保留正在使用的前端。

```powershell
$atlas = Read-Host 'Atlas SSH 主机别名或用户@主机'
$revision = git rev-parse --short HEAD
$targetDir = "sorting-web-candidates/workbench-$revision"
ssh $atlas "mkdir -p sorting-web-candidates && test ! -e $targetDir"
if ($LASTEXITCODE -ne 0) { throw 'SSH 检查失败，或目标版本目录已存在' }
scp -r dist "${atlas}:$targetDir"
if ($LASTEXITCODE -ne 0) { throw '前端构建目录传输失败' }
```

到 Atlas 后，确认新目录包含 `index.html`、`console-config.json`、模型权重、词表和 WebAssembly 文件。沿用站点已有的数据库、图像目录、签名环境和 ROS 2 配置。等现有批次结束后，再切换 FastAPI 的静态目录。若 Atlas 仍使用较早的后端，先按现场试用文档核对软件版本及现有相机和三维接口。 [工作台现场试用](workbench-atlas.md) · [后端运行说明](backend-api.md)

以下示例在 Atlas 已加载当前 ROS 2 工作区、切换到部署用户并设置既有 `DATABASE`、`IMAGE_ROOT` 及签名环境后使用。后端的允许来源使用操作电脑浏览器打开的地址。如果现场另有合法访问地址，同一命令可重复提供 `--allowed-origin`。

```bash
read -r -p '输入构建电脑的提交短号: ' WEB_REVISION
STATIC_ROOT="$HOME/sorting-web-candidates/workbench-$WEB_REVISION"
test -s "$STATIC_ROOT/index.html" &&
test -s "$STATIC_ROOT/console-config.json" &&
test -s "$STATIC_ROOT/voice/sherpa/encoder-epoch-99-avg-1.int8.onnx" &&
test -s "$STATIC_ROOT/voice/sherpa/runtime/prebuilt/asr.wasm"
```

确认上述检查通过后，按既有方式启动单个 Web 后端，使用以下静态目录和监听配置：

```bash
: "${DATABASE:?请设置已核对的数据库路径}" "${IMAGE_ROOT:?请设置已核对的图像目录}"
ros2 run dofbot_sorting sorting_backend serve \
  --database "$DATABASE" --image-root "$IMAGE_ROOT" \
  --static-root "$STATIC_ROOT" --host 127.0.0.1 --port 8000 \
  --allowed-origin http://127.0.0.1:8765
```

## 3. 在操作电脑打开工作台

每台需要操作的电脑都使用自己的 SSH 转发和麦克风。下面以 Windows PowerShell 为例，转发期间保持终端打开。操作电脑上的浏览器从 Atlas 加载打包好的模型，操作电脑只需能通过局域网连接 Atlas。

```powershell
$atlas = Read-Host 'Atlas SSH 主机别名或用户@主机'
ssh -N -L 127.0.0.1:8765:127.0.0.1:8000 $atlas
```

1. 先打开 [工作台示例页](http://127.0.0.1:8765/?demo=1)，将场景切到「准备启动」。开启「语音」并允许麦克风，报「红色、蓝色」，核对显示顺序。示例模式使用浏览器内的示例批次和数据。
2. 打开 [正式工作台](http://127.0.0.1:8765/)。按现场流程完成设备就绪检查。取得控制权后，在准备页开启语音，等状态显示「正在监听」。
3. 报出颜色、核对顺序后，再单独说「开始分拣」。正式模式的启动请求可能触发机械臂动作。执行中单独说「停止分拣」等同网页停止按钮。麦克风断开后用网页按钮停止。

如果页面提示语音资源不可用，先检查部署的 `dist/voice/sherpa/` 是否完整，再检查浏览器的麦克风权限和访问地址。若页面能打开但控制请求被拒绝，核对浏览器实际使用的地址是否列入后端的 `--allowed-origin`。若现场保留普通局域网 HTTP 入口，可通过该入口继续手动操作。
