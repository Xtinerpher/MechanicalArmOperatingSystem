# Atlas 视觉部署文件

- `infer_atlas.py`：独立图片或显式相机输入的视觉推理入口；导入不连接设备，不导入Arm_Lib，不发送运动命令。
- `convert_atlas.sh`：在用户目标环境读取实际SoC并运行ATC；不猜测芯片型号，不安装依赖，不修改系统配置。
- 部署资源和权重输出在 `vision/runs/`，不提交大文件；原始权重、训练结果和课程工具原码不改。
- 使用已有运行时；ONNX Runtime后端仅供本机一致性检查。未运行的Atlas转换、NPU推理或相机流程明确注明未验证。
- 用户已实测目标为 Ascend310B1、CANN 6.2.RC1。本机 Docker Linux amd64 已完成匹配版本 ATC 转换，含 OM 的当前包为 `vision/runs/fourth180_export_20261030/fourth180_atlas_om_20261030.tar.gz`；本机离线命令和日志保存在 `.environment-setup/atc-local-20261030/`。该转换不代表 Atlas NPU 或相机已验证。
