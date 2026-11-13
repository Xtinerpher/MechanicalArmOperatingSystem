# 第四轮 Atlas 部署说明

2026-10-30 已在 Windows 本机的 Docker Linux 容器中，用 CANN 6.2.RC1 将第四轮 YOLOv5s v7.0 最佳权重转换为 Ascend310B1 的 OM。用户已实测确认目标芯片与 CANN 版本。

2026-11-01 用户反馈模型已在实际设备测试，结果良好。该进展属于用户现场反馈，Codex 未远程执行测试；尚未取得本次图片、完整日志和正式精度、耗时统计，不将其表述为 F1 或整机验收通过。本阶段优先确认团队接口，其他测试暂缓。

## 部署文件

部署包：`vision/runs/fourth180_export_20261030/fourth180_atlas_om_20261030.tar.gz`，52,108,433 字节，约 49.69 MiB。手动拷贝到 Atlas 即可，无须在设备上再次运行 ATC。

部署包 SHA256：`b1f7155cee0978e880d703c139ec5a099c2c576d041a1bdc3d1a836b372dc879`。

包内 `output/fourth180_bs1.om` 为 15,241,561 字节，SHA256：`d69a8913322bedf31d335760cfdd3dd56ec32dbd6e913ac9c450f1a8028ac8d3`。

原始权重为 `vision/runs/fourth180_topface/weights/best.pt`，SHA256：`0a4094ba0cb8f73b44070ea83c7b7c74fcedd9d55c676ebf8b0248f2ad78bfd8`。ONNX SHA256：`9dd2a0d2f302cadcf3035ad7375d49c4690fd03c2477f6676385da361af5d9b5`。两者均未因转换修改。

模型类别依次为 red、green、blue、yellow，检测框表示彩色顶面。ONNX 为 opset11、float32 输入；OM 为 FP16 输入 `[1,3,640,640]`、FP16 输出 `[1,25200,9]`，模型不含 NMS，后处理由推理脚本完成。

## 第一步：手动拷贝与解压

本机文件：

```text
D:\Code\PythonProject\MechanicalArmOperatingSystem\vision\runs\fourth180_export_20261030\fourth180_atlas_om_20261030.tar.gz
```

手动拷贝至 Atlas 的 `/home/`，在已激活 `ros-arm-env` 且能够导入 `acl`、`ais_bench` 的终端执行：

```bash
cd /home
tar -xzf fourth180_atlas_om_20261030.tar.gz
cd fourth180_atlas_om_20261030
```

## 第二步：静态图片推理

```bash
python infer_atlas.py --model output/fourth180_bs1.om --input samples --output-dir results_static_01
```

程序通过 `ais_bench.InferSession` 调用 NPU，默认置信度 0.25、类别 NMS IoU 0.45。结果保存在 `results_static_01/`，包括每图 JSON、带框 JPG 和汇总 `results.json`。该目录已经存在时更换新名称，例如 `results_static_02`。现场保存的图片或图片目录可以替换 `--input` 后的 `samples`。

程序只进行视觉推理，不导入 Arm_Lib，不发送运动命令；JSON 为当前独立检查输出，不能当作团队已确认的 ROS2 公共接口。

## 第三步：读取实际相机一帧

先确认静态图片结果，再执行以下命令；相机索引 0 按现场实际连接调整：

```bash
python infer_atlas.py --model output/fourth180_bs1.om --camera 0 --frames 1 --output-dir results_camera_01
```

保存原始帧、标注图和 JSON，取流失败会明确报错。此命令不自动移动机械臂至观察位，不执行定位换算或抓取。

## 本机转换环境与记录

- 容器为 `fourth180-atc-cann62`，Linux amd64、Ubuntu 20.04。基础镜像 `public.ecr.aws/docker/library/ubuntu:20.04`，摘要为 `sha256:8feb4d8ca5354def3d8fce243717141ce31e2c428701f6682bd2fafe15388214`。
- 华为官方 x86_64 CANN 6.2.RC1，内部版本 `V100R003C10SPC001B303`，与目标版本一致。安装包 SHA256：`05d51040b09c5de64b0b43acbb91ccadef230d670a3db08d2537f87bb25d9d6a`，MD5 与 OBS ETag 相符。
- ATC 组件、Python 3.8、依赖仅安装在容器内，未安装 Windows 全局依赖或昇腾驱动。本机无 NPU，通过当前进程加载 CANN 自带 `x86_64-linux/devlib` 库进行离线转换。
- Docker 经用户手动清理授权的临时套接字后恢复。阿里 Ubuntu 源返回 403，改用华为源；ATC 首次缺少 `libascend_hal.so`，配置上述离线库路径后继续；第二次缺少 `libxml2.so.2`，在容器安装 libxml2 后转换成功。错误与成功日志全部保留。
- 实际转换于 2026-10-30 09:51:10–09:51:34 UTC 完成，ATC 返回 0 并输出 `ATC run success`。随后 OM 转 JSON 也返回 0，从实际产物确认 `soc_version=Ascend310B1`、ATC/OPP 内部版本 `6.2.1.0.302`，输入输出形状及 FP16 类型正确。
- 完整日志、安装包校验、OM 元数据和转换命令保存在 `.environment-setup/atc-local-20261030/`。其中 `run_atc.sh` 使用本机容器挂载路径 `/work` 和 `/export`，不能直接在 Atlas 运行。
- 包内提供 `output/conversion.log`、`conversion_verification.json`、`model.json`、推理入口、5 张样例图、ONNX、原导出对照证据和 `SHA256SUMS`。18 个文件逐一与压缩包内容核对通过；汇总记录在 `vision/runs/fourth180_export_20261030/om_package_verification.json`。

转换时实际使用的参数：

```bash
atc --model=/export/fourth180.onnx \
    --framework=5 \
    --output=/work/output/fourth180_bs1 \
    --input_format=NCHW \
    --input_shape='images:1,3,640,640' \
    --soc_version=Ascend310B1 \
    --input_fp16_nodes=images \
    --output_type=FP16 \
    --log=error
```

## 已验证的层次与剩余事项

此前已使用课程独立环境完成 ONNX checker、零输入对照、5 张真实图片的 PyTorch 与 ONNX Runtime 一致性检查。NumPy 后处理的类别和数量与历史 GPU 预测一致，原图坐标最大差约 0.144 像素、分数最大差约 0.000615；同环境原始输出按 rtol 0.001、atol 0.003 对照通过。推理入口的坐标还原、空结果、类别 NMS、置信度乘积和错误形状共 5 项检查通过。相关记录在 `.environment-setup/fourth-export-20261030/` 和包内验证文件中。本轮没有修改推理代码。

本机直接取得的证据为 ATC 实际转换成功、OM 元数据核验和包内文件校验；用户另行反馈实际设备测试良好。尚无正式现场精度和耗时统计，不能据此声称验收达标。原模型的重复框和侧面误检不会因格式转换自动消失。

`inference_call_ms` 测量同步 InferSession 调用，包含调用与数据传输开销，不直接作为正式 100 帧纯推理 P95 验收。需在 Atlas 上实际比较颜色、框位置与分数，再开展端侧耗时测试。
