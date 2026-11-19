# 本地核心接入记录

来源为用户指定压缩包，SHA256 为 `5a7587eba9f95339747db1eeaa13246971a4dc155068ae5958411114cc4d7028`。正式应用没有引入第二套原型主循环、相机拥有者或动作进程。

2026-11-19 更新使用 `Robotic-Arm-Prototype-0.1.1.tar.gz`，SHA256 为 `625e1fe3f65607cee5841b2b69d38dc9450138331b2aed4c7aee8a32ffcdeefc`。新版观察位和四角作为成套来源写入 `config/local-source.json`。板面尺寸、XY 偏移、桶位、普通 IK 和十一步抓放顺序与原包相同。原型的现场记录覆盖一个绿色积木位置，正式系统需要独立验证。

## 文件对应

- 原 `geometry.py` 的四角点透视矩阵和 BoardCoordinates，分别由 `preprocess.rectify_image`、配置及 `localization.Localizer` 表达。历史参数在应用 `config/local-source.json`。
- `motion.MotionExecutor` 通过六舵机联合指令执行观察和抓放。观察位与夹爪回读均已到位时跳过两步归位。所有运动阶段核对六路回读，出现异常时停止后续动作，等待现场检查。
- 原 `dofbot_server.cpp`、运动学头文件、URDF 和 AArch64 原生库作为数学来源；服务补齐 success/reason/joints，与团队生成类型一致。服务仍名为 trial_service，启动时 remap 至 /kinematics。
- 公共 Motion.action 不变。颜色桶映射保留 harmful/kitchen/recyclable/other。

## 软件核对

同一固定随机图像：透视结果逐像素相等；进入 FP16 SDK 边界后的模型输入相等，最大差为零。此结果只覆盖 640×480 输入和当前离线算术，不表示真实模型输出已验证。

四个固定像素中心的毫米 XY 与原公式在 1e-12 容差内相同。四色桶各十一条六舵机联合指令、夹爪及持续时间与直接运行原包纯策略生成的日志逐项相同。正式适配不运行原包设备入口。

比较发现透视矩阵的任意比例归一化虽数学等价，却会改变 OpenCV 插值取整；实现验证矩阵但保留其原始数值，避免像素差异。

18 项动作回归通过，覆盖无效逆解、错误平面、阶段回读、编号重复和未知阻断。模型输出、IK/FK 原生数学、ROS 构建及实物尚未验证。

## 真实配置条件

source_snapshot 不是 measured，也不能直接通过 VisionConfig.load。真实平面 Z、允许误差、工作区、设备关节限位及当前标定证据必须现场取得。tar_z=0 仅为普通 IK 的求解模式；公共毫米点保留物理含义。

默认 dry-run 记录并回显姿态，不加载 Arm_Lib。真实模式需要显式 --mode real 和 kind=measured、verified=true 的动作 JSON 配置；配置完整性不代替现场核验与动作授权。

## 模型输出的已知边界

本轮只证明固定图透视与 SDK 边界 FP16 输入一致，没有运行真实 OM 比较候选。正式服务保留候选阈值与任务采纳阈值分离、确定性的逐类 NMS、框还原后整数取整且不裁剪；压缩包的输出过滤和取整并非所有输入都相同。真实输出的颜色、配对、框和分数差异仍须在相同模型与阈值下逐项记录，不能用输入一致替代推理输出一致。
