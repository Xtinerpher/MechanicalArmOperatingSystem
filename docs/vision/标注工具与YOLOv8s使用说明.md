# 标注工具与 YOLO 训练使用说明

## 当前可以做什么

2026 年 10 月 23 日，工作图片统一放在仓库根目录 `datasets/`。`annotation/` 保存 206 张课程原图，人工标注后用于训练和验证；`test/` 保存 16 张另拍补充图，单独留出测试；`reference/` 保存 8 张拼图裁剪和 2 张网络参考图，不参与正式训练或验收。编号未改变，`datasets/编号来源对照.csv` 可查原名和当前目录，资料原件全部保留。

前 140 张已完成人工标注，程序检查及 TXT 导出通过，共 318 个彩色顶面目标。首轮 60 张结果见 `首次顶面训练记录.md`；第二轮 100 张随机划分结果见 `第二轮训练准备记录.md`。第三轮快照 `datasets/first140_topface/` 使用固定随机种子抽取 15 张验证，其余 125 张训练，并从第二轮最佳权重初始化。由于素材未提供场景编号，随机划分可能把相似场景分到两边，结果只用于探索，不能作为独立测试。留出测试图主要覆盖蓝、黄两色，不能代表完整四色验收；最终验收仍需本组实际相机的独立数据。

## 使用标注工具

Labelme 安装在用户确认的 `.tools/labelme-env/`，与现有 `.venv` 训练环境分开。项目配置给出四种颜色和固定顺序，JSON 可以包含内嵌图片数据，矩形工具快捷键为 `Ctrl+R`。启动命令：

```powershell
powershell -NoProfile -File vision\scripts\start_labelme.ps1
powershell -NoProfile -File vision\scripts\start_labelme.ps1 -Dataset test
```

上述命令分别打开标注集与测试集；桌面快捷方式工作按用户要求暂停，不依赖快捷方式启动。图片原尺寸不变，每件积木一个矩形，按平台教程框住彩色顶面，不包括侧面图案，排除阴影和桌面线。框的含义仍需在正式定位对接前与定位负责人确认。JSON 与图片保存在对应集合的同一目录，不是训练 TXT。

用 `vision/scripts/export_labelme_yolo.py` 导出，示例见 `datasets/README.md`，训练和测试的 TXT 分别写入各自 `labels/`。类别编号与 `vision/config/dataset_classes.yaml` 一致：red=0、green=1、blue=2、yellow=3。导出器检查源图尺寸、矩形边界和类别；未标图不输出标签，已确认的空背景 JSON 可导出空标签；已有文件拒绝覆盖。

## 使用 YOLOv5s

本阶段按用户决定采用课程适配工具配套的 YOLOv5s，版本固定为 v7.0。权重位于 `vision/models/yolov5s.pt`，大小 14,808,437 字节；下载地址来自适配工具官方版本索引，使用华为 OBS 国内源。SHA256 为 `8b3b748c1e592ddd8868022e8732fde20025197328490623cc16c6f24d0782ee`。

已用适配工具配套的 YOLOv5 v7 源码加载权重，并对一张真实课程图片完成 CPU 前向推理，输出为 `[1, 25200, 85]`，数值有效。这是通用 80 类预训练模型，尚未学会四色积木，不能据此评估四色精度。

现有 `.venv` 的 GPU PyTorch 已通过此前的 YOLOv8s 图片推理检查；原始 `vision/models/yolov8s.pt` 也已保留。课程配套 Conda 环境中的 PyTorch 1.8.0 是 CPU 版。YOLOv5s 已在 `.venv` 完成 30 轮真实 GPU 试训，并可在课程 CPU 环境加载新权重做前向推理；导出和 Atlas 运行尚未验证。

已固定首批标签及训练快照。GPU 兼容副本位于 `.tools/model-adapter/yolov5_v7_gpu/`，保留课程工具原始代码。实际训练状态、参数与运行命令见 `首次顶面训练记录.md`；课程导出及 Atlas 验证另行完成。

## 模型适配工具

工具和配套环境放在 `.tools/model-adapter/`：`app/` 是安装程序，`envs/model-adapter-tool/` 是独立课程 Conda 环境，`downloads/` 保留官方安装资源。使用已有 Anaconda，不重装，不修改全局 PATH。通过以下入口提供当前进程所需环境：

```powershell
powershell -NoProfile -File vision\scripts\start_model_adapter.ps1
```

默认使用本机已有 `D:\Code\anaconda3`，其他电脑可通过 `-CondaRoot` 指定。启动脚本只对子进程提供 PATH、环境目录和 `RunAsInvoker`，按当前用户权限打开工具，不执行 `conda init` 或写全局配置。

本次安装包版本为 1.2.5，检测选项包括 YOLOv5s、YOLOv5n、YOLOv5l、YOLOv5x，配套检测源码采用 v7.0。本项目选用其中的 YOLOv5s。工具已实际打开到主界面，Conda 和 Git 检查通过；本次训练通过独立 GPU 入口执行，未执行工具 GUI 内训练、U+ 平台转换或 Atlas 推理，尚未获得已验证可用的 `.om` 模型。

官方环境迁移清单中有 6 条已失效的旧版 certifi 元数据记录，已如实记录并跳过，未补造文件；其余 43,373 条记录已处理。最初被运行中解释器占用的 3 个文件已用外部解释器完成重试，无剩余迁移错误。

官方资源来自华为 Gitee 仓库指向的华为 OBS：

- 仓库：`https://gitee.com/HUAWEI-ASCEND/ascend-devkit-model-adapter`
- 资源目录：`https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/Atlas%20200I%20DK%20A2/DevKit/tools/latest/`

详细下载哈希、环境修复与软件验证结果保存在本机 `.environment-setup/annotation-20261023/`，不提交环境或大文件。

普通 Python 依赖优先考虑清华、阿里镜像。本次清华下载速度不足、阿里未返回所需包，Labelme 最终使用华为国内镜像安装；课程适配工具和 YOLOv5s 权重使用工具指定的华为官方国内源。

## 本轮验证结果

232 张图片编号连续，副本哈希及尺寸均与来源一致；206 张课程图用于人工标注训练候选，16 张另拍图留出测试，10 张仅供参考。前 140 张课程图已有人工顶面标签，其余仍待标注。第三轮快照含 125 张训练、15 张随机验证，全部 318 个目标通过导出检查。标签和快照校验通过，训练入口支持指定数据集目录。未连接 Atlas、相机或机械臂，没有进行实体动作。
