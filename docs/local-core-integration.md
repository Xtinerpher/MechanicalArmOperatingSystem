# 本地核心接入记录

来源为用户指定压缩包，SHA256 为 `5a7587eba9f95339747db1eeaa13246971a4dc155068ae5958411114cc4d7028`。正式应用没有引入第二套原型主循环、相机拥有者或动作进程。

## 文件对应

- 原 `geometry.py` 的四角点透视矩阵和 BoardCoordinates，分别由 `preprocess.rectify_image`、配置及 `localization.Localizer` 表达。历史参数在应用 `config/local-source.json`。
- 原 `garbage_grap.py` 的 observe 两步、抓放十一步、夹爪及持续时间，由 `motion.MotionExecutor` 通过 combined move_pose 执行。增加每阶段真实姿态回读和失败阻断，不更改本地关节顺序。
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
