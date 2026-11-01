# Issue #8：视觉扫描与定位验证记录

后续已有真实 OM 包可用，已恢复独立工作树并调整 SDK 适配；当前状态见
[2026-11-01 续验记录](2026-11-01-8-om-adapter.md)。以下保留十月草稿的证据边界。

范围：`feat/8-vision-scan-calibrated-localization`，基线
`ea01b30df9630ae15ed91bee0bbb7d0ce3d1ffe0`。当前为未提交工作树；最终提交需另行审批。
本轮用户确认尚无训练模型和现场标定，先交付软件，将 Atlas 验收保留待办。

## 软件验证

环境：本地 WSL，CPython 3.10.12；隔离环境 `/tmp/issue8-mirror-deps`，
NumPy 1.26.4、OpenCV headless 4.10.0.84、pytest 8.3.5、mypy 1.15.0。
固定像素和预测张量只证明软件契约，不能证明模型精度。

- 包测试：**26 通过、16 跳过**。跳过项需 Humble，包括新增 DDS 扫描往返和已安装相机入口检查。
- 工作流回归：**36 通过**。
- 新增 8 个模块的 mypy（含未注解函数体检查）通过。
- `fast_checks.py` 检查 289 个源文件/文档通过；本地未安装 ShellCheck，GitHub 的 fast-checks 会安装它。
- 已知样例覆盖整数缩放/奇数填充、RGB/NCHW 数值、透视方向、毫米/单位缩放、不可逆标定、空间不匹配、图像/基座越界及透视无效分母。
- 扫描覆盖低置信度、空检测、同色 NMS/独立候选、坏张量、故障状态、部分证据保存、PNG 解码/标注空间、重复编号/重启、缺失与损坏资源。
- 单图命令使用固定 PNG 和 `.npy` 输出跑通，无 ROS、相机或昇腾 SDK。人工查看临时标注样例，红色 0.9 与蓝色 0.2 候选、编号和框正确；样例不作为模型或实物证据。

复现命令（仓库根目录，依赖已装入上述隔离环境）：

```bash
SORTING_SRC=remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting
PYTHONPATH="$SORTING_SRC" /tmp/issue8-mirror-deps/bin/python -m pytest \
  "$SORTING_SRC/test" -q -o cache_dir=/tmp/issue8-pytest-cache
python3 -m unittest discover -s tests -q
/tmp/issue8-mirror-deps/bin/mypy --check-untyped-defs --ignore-missing-imports \
  --follow-imports=silent \
  "$SORTING_SRC"/dofbot_sorting/{preprocess,localization,vision,vision_config,images,vision_devices,vision_check,ros_vision}.py
python3 scripts/ci/fast_checks.py
```

`--ignore-missing-imports` 允许当前环境缺失的 ROS/昇腾 SDK；类型检查不证明这些外部 API 的实际兼容性。

ROS 检查命令 `bash scripts/ci/run_ros.sh` **未通过启动**：WSL 未启用 Docker Desktop 集成，
没有进入镜像构建、colcon 或 DDS 执行。不能把跳过项记为 ROS 通过。
待 Docker 可用或获准推送后，在受测提交上运行现有 ROS CI；
新增集成测试使用替身相机/推理和真实图像存储，没有舵机或运动学调用。

审查基线同上；规范轴无发现，规格轴发现一项“边缘候选导致全扫描失败”的问题并已修复。
新增混合候选回归确认：保留未裁剪框，`Localizer` 单独拒绝越界候选，其他可靠候选仍能得到正确毫米坐标。
无效张量仍作为全局推理故障。最终复核及新文件空白检查包含未跟踪文件，不能只依赖空的 `BASE...HEAD` diff。

## Atlas 验收：尚未执行

缺少真实 YOLOv5s 权重、导出/转换产物、已冻结运行时和现场标定。
下列检查均待现场完成，不能据本记录关闭 #8 或通过 G2：

1. 冻结训练代码/类别表、权重、ONNX 导出、ATC、CANN、驱动、Python、NumPy、OpenCV、ais_bench/aclruntime 版本；保存模型和配置 SHA-256。
2. 在允许摆放朝向和有效工作区测量标定；记录设备/相机、原始分辨率、透视目标尺寸、图像空间、观察关节角、标定版本、适用条件、基座映射单位、抓取高度和工作区边界。
3. 用同一固定图像比较转换前与 `.om` 的输入、原始输出、候选颜色/分数/框及基座坐标；明确数值容差，验证低置信度、空结果、同色多候选和坏输出语义。
4. 先由 #7 的回读证据确认观察姿态，再请求新的 scan；不得用旧图像或示例配置证明到位。记录真实取像、预处理、推理、后处理、图像/元数据保存和总耗时。
5. 核对保存的原图、标定空间标注图、scan/batch 编号、候选编号、模型/标定版本及资源缺失错误。物理抓取与投放另行验收。

`MotionStatus=completed` 只证明控制序列结束；不证明到达标定姿态或实际正确投放。
