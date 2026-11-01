# 四色积木视觉模块

## 当前入口

- `deployment/infer_atlas.py`：第四轮 OM 图片或显式相机推理；只识别，不发送机械臂动作。实际命令见 [Atlas 部署说明](../docs/vision/第四轮Atlas部署说明.md)。
- `scripts/train_yolov5_local.py`、`scripts/export_yolov5_onnx.py`：本机课程 YOLOv5s v7.0 训练与导出入口，依赖已准备的课程工具和对应 Python 环境；`requirements.txt` 仅覆盖下述离线基线，不代表训练或 Atlas 的全部依赖。
- `python -m vision`：HSV 静态图片基线，以下各节说明此入口。

第四轮模型已完成本机转换，2026-11-01 用户反馈实际设备测试效果良好。尚未完成正式精度和耗时验收，也未将独立 JSON 输出作为团队 ROS 2 接口。权重和数据不纳入 Git，来源和哈希见 [模型版本清单](../docs/vision/第四轮模型版本清单.json)。

## 用途

本目录提供独立的静态图片离线识别基线：读取单张 BGR 图片或单层图片目录，使用 OpenCV HSV 阈值分割红、黄、绿、蓝四种颜色，经过 3x3 开闭运算和轮廓面积过滤后，输出彩色顶面区域框及轮廓填充率。它不连接相机、Atlas、ROS 2 或机械臂，不执行任何设备动作，也不使用模型或 GPU 推理。

## 实际平台与版本

- 平台：Windows 11，`10.0.26300-SP0`，64 位 Python。
- 本地解释器：`Python 3.14.5`。
- 实际验证依赖：`numpy 2.5.4`、`opencv-python 5.0.0.93`、`PyYAML 6.0.3`、`pytest 9.1.1`。
- `requirements.txt` 只声明兼容范围：`numpy>=1.26,<3`、`opencv-python>=4.8,<6`、`PyYAML>=6,<7`。本文档编写时未执行依赖安装。

## 可复制命令

本机项目环境已经安装依赖，无需重复安装。若在没有 `.venv` 的新 Windows 检出目录准备离线基线，可使用已经安装的 Python 执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r vision\requirements.txt pytest
```

该基线使用 CPU 上的 OpenCV，不需要安装 PyTorch 或 ROS 2；本机已经安装的 GPU PyTorch 留供后续模型训练使用。以上兼容范围没有在所有版本组合上验证，当前实际通过的版本见前节。

在仓库根目录使用项目虚拟环境。推荐先生成不依赖课程参考图的合成样例，再执行离线推理：

```powershell
.\.venv\Scripts\python.exe -m vision.generate_samples --output-dir vision\sample_data\synthetic
.\.venv\Scripts\python.exe -m vision infer --input vision\sample_data\synthetic --output-dir vision\runs\synthetic
.\.venv\Scripts\python.exe -m pytest tests\vision -q -p no:cacheprovider
```

生成器和推理程序均不覆盖已有产物。如果 `vision/sample_data/synthetic` 已有图片，可以直接使用它运行推理；需要重新生成时指定新的样例目录。如果 `vision/runs/synthetic` 已有输出，请改用例如 `vision\runs\synthetic_02`。已有参考结果目录 `vision/runs/course_reference` 也会触发不覆盖保护，不要对同一目录重跑。

单图推理示例：

```powershell
.\.venv\Scripts\python.exe -m vision infer --input vision\sample_data\synthetic\four_colors.png --output-dir vision\runs\synthetic_single
```

指定配置示例：

```powershell
.\.venv\Scripts\python.exe -m vision infer --input vision\sample_data\synthetic --output-dir vision\runs\synthetic_custom --config vision\config\color_baseline.yaml
```

## 合成样例

`python -m vision.generate_samples --output-dir <新目录>` 只使用 NumPy、OpenCV 和现有 PNG 写入函数生成固定尺寸、固定颜色的演示图，不连接相机、ROS 2、Atlas 或机械臂。它生成：

- `four_colors.png`：红、黄、绿、蓝四个分离矩形。
- `empty.png`：无目标背景。
- `edge_blue.png`：贴在右边界和下边界的蓝色区域。
- `red_hue_wrap.png`：Hue 0 与 Hue 175 的两个红色区域。
- `two_green.png`：两个分离绿色区域。
- `expected.json`：记录每张图的 `color` 与 `bbox_px` 真值框，`bbox_format=xyxy_exclusive`、`bbox_kind=colored_region`。

生成器在写文件前检查全部目标；任一目标已存在时整批拒绝覆盖。`expected.json` 是合成图真值，不是模型检测结果。

Python API：

```python
from vision import detect_colors, load_config

config = load_config()
detections = detect_colors(image_bgr, config)
```

`detect_colors` 只处理内存中的非空 `uint8`、三通道 BGR 数组，不读写文件。

## 输入输出约定

- 输入：单图或单层目录；支持 `.png`、`.jpg`、`.jpeg`、`.bmp`，目录中的 manifest 等非图片文件会被忽略。
- 每张图输出 `<源文件名含扩展名>.json` 和 `<源文件名含扩展名>_annotated.png`，例如 `scene_01.png.json`、`scene_01.png_annotated.png`。
- `bbox_format=xyxy_exclusive`，即 `bbox_px=[xmin, ymin, xmax, ymax]`，右、下边界不包含在框内。
- `bbox_kind=colored_region`。框表示被阈值命中的彩色顶面区域，不是完整立方体的物理边界框，也不是抓取点。
- `score_kind=contour_fill_ratio`。`score=轮廓面积/(bbox宽*bbox高)`，裁剪到 `[0, 1]`；它是轮廓填充率，不是检测置信度或准确率。
- 无目标时成功写入空 `detections` 和 `status=no_target`；空文件或损坏图片记为错误，空文件会得到明确的 `file is empty` 提示，不会伪造无目标结果。
- 批处理会继续处理其他图片，并写 `summary.json`；任一图片失败时进程退出码为 2，全部成功为 0。无输入、配置错误或输出冲突也返回 2，并在 stderr 说明原因。
- 已有目标文件时整批拒绝写入，不覆盖旧文件。输出目录中的路径字段使用相对文件名，避免写入个人绝对路径。
- 读写使用 `numpy.fromfile` / `cv2.imdecode` 与 `cv2.imencode` / `tofile`，支持 Windows 中文路径。标注图保持原图宽高。

## 配置与判定

默认配置位于 `vision/config/color_baseline.yaml`。HSV 范围为 OpenCV 的 `H∈[0,179]、S∈[0,255]、V∈[0,255]`；红色使用两段 Hue，黄色、绿色、蓝色各一段。配置加载时校验四类颜色、各段上下界、通道范围、正奇数核尺寸和有限正数最小轮廓面积；`nan`、`inf` 会被拒绝。

当前参考图验证只说明离线 HSV 基线在这些课程裁剪图上的可运行性和输出一致性，不等同于现场 F1、mAP、ROS 2 接口或 Atlas 验收。

## 局限与未验证事项

- 固定阈值对光照、白平衡、阴影、反光和相机色彩响应敏感，未做自适应阈值或颜色校准。
- 只提取彩色顶面区域，未恢复完整立方体几何，未估计位姿，也未判断可抓取性。
- 未处理严重遮挡、运动模糊、多相机视角或连续视频跟踪。
- 未连接真实相机，未验证现场光照与镜头；未运行 ROS 2 节点、机械臂动作或 Atlas。
- 未进行 mAP/F1 评测，也未将课程参考拼图结果作为现场性能结论。

## 数据采集准备与标注练习

采集、标框、类别编号、来源分组及训练/验证/测试划分要求见 [数据采集与标注规范](../docs/vision/数据采集与标注规范.md)，现场可使用 [采集记录模板](../docs/vision/采集记录模板.csv)。每色至少 100 个标注实例、独立测试每色至少 20 个是数量目标，当前尚无正式现场数据。

四张单件参考图的人工框包含积木可见顶面与侧面，含义为 `whole_visible_object`，与 HSV 输出的 `colored_region` 不同。练习配置位于 `config/annotation_practice.json`，类别编号唯一来源为 `config/dataset_classes.yaml`；这些编号不自动成为团队公共接口。

在仓库根目录执行：

```powershell
.\.venv\Scripts\python.exe -m vision.prepare_annotation_practice --source-dir vision\sample_data\course_reference --output-dir vision\sample_data\annotation_practice
.\.venv\Scripts\python.exe -m vision.check_dataset --manifest vision\sample_data\annotation_practice\manifest.json --mode practice
```

生成器保留原尺寸，输出 `images/`、`labels/`、`previews/`、`manifest.json` 和 `contact_sheet.png`；已有输出时拒绝覆盖。源图片需要先按来源说明取得，本地参考图片不随仓库分发。输出路径仍被样例数据忽略规则排除。

检查器只读，成功退出码为 0，错误退出码为 2，标准输出为 JSON。正式数据使用 `--mode formal`（默认）；练习清单在正式模式下应被拒绝。检查覆盖标签数值、图片可读性、缺失文件、相同文件重复和同来源分组跨集合，不能自动证明来源真实或框贴合，也不能检测所有相似画面。人工标注仍须逐图复核。

## 平台素材标注与 YOLO 准备

工作图片统一放在仓库根目录 [datasets](../datasets/README.md)：`annotation/` 有 206 张课程图片，用于标注训练候选；`test/` 有 16 张单独来源的离线测试图，主要覆盖蓝、黄；`reference/` 有 10 张参考图。图片和 Labelme JSON 放在同一层，训练与测试分别导出 TXT，不随机混拆来源。训练目标采用课程工具配套的 YOLOv5s v7.0，已下载并完成 CPU 图片前向检查；已完成首批顶面数据的 30 轮 GPU 试训，Atlas 转换尚未验证；结果见 [首次顶面训练记录](../docs/vision/首次顶面训练记录.md)。标注工具、导出命令及权重来源见 [使用说明](../docs/vision/标注工具与YOLOv8s使用说明.md)。

```powershell
powershell -NoProfile -File vision\scripts\start_labelme.ps1
```

选择矩形工具或按 `Ctrl+R`，按 red、green、blue、yellow 标注各目标。JSON 与图片同层保存在 `datasets/annotation/` 或 `datasets/test/`；使用 `scripts/export_labelme_yolo.py` 转成 YOLO TXT，不将未标注图片当作空背景。训练使用本项目 `.venv`，不使用模型适配工具的旧 CPU 环境。
