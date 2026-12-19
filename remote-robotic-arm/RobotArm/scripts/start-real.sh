#!/bin/bash
# Atlas production console. Never submits a batch or a motion goal.
cd /home/HwHiAiUser/RobotArm || exit 1
source ros2_dofbot_ws/setenv.sh || exit 1
umask 077
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
exec python -u /dev/fd/3 "$@" 3<<'PY'
import argparse
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request

from dofbot_sorting.camera_stream import BOARD_FOCUS_MIN, BOARD_FOCUS_VERSION
from dofbot_sorting.runtime_config import load_motion, match_profiles
from dofbot_sorting.storage import Queries, initialize_database
from dofbot_sorting.vision_config import VisionConfig

root = Path.cwd()
ws = root / 'ros2_dofbot_ws'
app = ws / 'src/dofbot_sorting'
run = root / 'artifacts/real-system'
db = run / 'records.sqlite'
images = run / 'images'
secret = run / '.page-secret'
settings = run / 'site.json'
vision, motion = run / 'vision.json', run / 'motion.json'
model = Path('/home/fourth180_atlas_om_20261030/output/fourth180_bs1.om')
helper = root / 'artifacts/sorting-v4l2'
web = app / 'web/dist'
url = 'http://127.0.0.1:8765'
programs = {name: ws / 'install' / pkg / 'lib' / pkg / name for pkg, names in [
    ('dofbot_moveit', ['dofbot_server']),
    ('dofbot_sorting', ['sorting_vision','sorting_motion','sorting_coordinator','sorting_backend'])
] for name in names}
children = {}
stopping = False


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    tmp.replace(path)


def profiles(vp, mp, verified):
    v = VisionConfig.load(vp)
    m, _, data = load_motion(mp, real=verified)
    match_profiles(v, m, data)
    require(v.data['kind'] == data['kind'] == 'measured' and v.data.get('placement_instructions'), '需要现场标定配置及摆放说明')
    require(not verified or v.data.get('verified') is True, '视觉尚未现场核验')
    require(data['model_version'] == 'sha256:' + digest(model), 'OM 模型摘要不一致')
    return v, data


def validate(s, v):
    require(s['format'] in ('mjpg','yuyv'), '格式必须是 mjpg 或 yuyv')
    for k in ('sharp','scan','motion','probe','score','web'):
        require(math.isfinite(s[k]) and s[k] > 0, '无效参数: ' + k)
    require(s['motion'] > 13.6, '动作预算须超过 11 步动作与稳定等待的 13.6 秒，并覆盖逆解、回读与通信')
    require(v.candidate_threshold <= s['score'] <= 1, '采纳阈值超出范围')
    http = json.loads((web / 'console-config.json').read_text())['requestTimeoutMs']/1000
    require(2*s['probe'] < s['web'] < http, f'需要 2 × 单探针超时 < Web ROS 超时 < {http} 秒；不满足时请先核对现场延迟与配置')


def configure(v, data, source):
    print('现场配置：', v.data['calibration_version'], v.data['camera'], v.calibration.workspace_mm, 'mm')
    print('观察位、桶位、夹爪与限位：', json.dumps(data['motion'], ensure_ascii=False))
    print('仅在相机、标定板、工作区、桶位、夹爪、限位均与配置相符，且空载低速单步核验通过后确认。')
    require(input('已实际核验请输入 VERIFIED，否则回车退出：').strip() == 'VERIFIED', '未核验，不启动')
    s = {'format': input('640x480 相机格式 (mjpg/yuyv)：').strip().lower()}
    print('请使用实测参数。动作超时需覆盖 11 步、逆解和回读；2 × 单探针超时 < Web ROS 超时 < 6 秒。')
    for k, label in [('sharp','清晰度下限'),('score','识别采纳阈值'),('scan','扫描超时(s)'),
                     ('motion','完整抓放超时(s)'),('probe','单设备探针超时(s)'),('web','Web ROS 超时(s)')]:
        s[k] = float(input('现场核定的' + label + '：'))
    validate(s, v)
    note = input('记录实际核验条件（人员、摆位、日期）：').strip()
    require(note, '必须记录核验条件')
    write(vision, dict(v.data, verified=True, conditions=note))
    write(motion, dict(data, verified=True, vision_config_sha256=digest(vision)))
    write(settings, dict(s, source=source, profiles=[digest(vision),digest(motion)], checked_at=time.strftime('%F %T')))


def pending():
    with Queries(db).connection() as c:
        require(c.execute('PRAGMA user_version').fetchone()[0] == 2, '只允许使用正式 v2 库')
        row = c.execute("SELECT state FROM batches WHERE state IN ('running','stopping','needs_review')").fetchone()
        live = c.execute("SELECT 1 FROM motions WHERE submission!='terminal'").fetchone()
        return (row[0] if row else None), bool(live)


def guard():
    if stopping:
        raise KeyboardInterrupt
    for name, proc in children.items():
        require(proc.poll() is None, f'{name} 已退出，查看 {run}/{name}.log')


def start(name, *args, extra=None):
    guard()
    print(f'[{len(children)+1}/5] 启动 {name}')
    with (run / (name + '.log')).open('ab') as out:
        out.write(time.strftime('\n=== %F %T ===\n').encode())
        out.flush()
        children[name] = subprocess.Popen([programs[name], *map(str, args)], stdin=subprocess.DEVNULL,
            stdout=out, stderr=subprocess.STDOUT, start_new_session=True, env={**os.environ, **(extra or {})})


def wait_for(test, seconds, label):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        guard()
        if test():
            return
        time.sleep(.4)
    raise RuntimeError(label + ' 等待超时，请检查 ' + str(run))


def http_ready():
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url + '/', timeout=2) as resp:
            return resp.read() == (web / 'index.html').read_bytes()
    except OSError:
        return False


def launch(node, s, review):
    import rclpy
    from dofbot_info.srv import RuntimeReadiness
    from std_srvs.srv import Trigger
    from dofbot_info.action import Motion
    from rclpy.action import ActionClient

    def services():
        return {name for name, _ in node.get_service_names_and_types()}

    def call(kind, name, timeout):
        client = node.create_client(kind, name)
        try:
            wait_for(client.service_is_ready, 30, name)
            future = client.call_async(kind.Request())
            rclpy.spin_until_future_complete(node, future, timeout_sec=timeout)
            require(future.done(), name + ' 检查超时')
            return future.result()
        finally:
            node.destroy_client(client)

    time.sleep(2)  # Allow discovery before admitting a second set of nodes.
    # DDS service discovery also lists the action client's own endpoints. Inspect before creating it.
    existing = [x for x in services() if x == '/kinematics' or x.startswith('/sorting/')]
    require(not existing, 'ROS 域已有分拣或运动学服务，禁止重复启动：' + str(existing))
    action = ActionClient(node, Motion, '/sorting/motion')
    require(not action.server_is_ready(), '已有动作服务，禁止重复启动')
    start('dofbot_server', '--ros-args', '-r', 'trial_service:=/kinematics')
    wait_for(lambda: '/kinematics' in services(), 45, '/kinematics')
    start('sorting_vision','--mode','real','--config',vision,'--model',model,'--camera-device','/dev/video0',
          '--preview-format',s['format'],'--sharpness-min',s['sharp'],'--image-root',images,'--v4l2-helper',helper)
    wait_for(lambda: '/sorting/vision_ready' in services(), 180, 'OM 预热')
    # Stream creation precedes the first frame. Only poll the read-only health probe.
    wait_for(lambda: call(Trigger, '/sorting/vision_ready', s['probe']).success, 12, '首帧与 OM 预检')
    start('sorting_motion','--mode','real','--config',motion)
    wait_for(action.server_is_ready, 35, '/sorting/motion')
    resp = call(Trigger, '/sorting/motion_ready', s['probe'])
    require(resp.success and json.loads(resp.message)['mode'] == 'real', '实机回读检查未通过')
    start('sorting_coordinator','--mode','real','--database',db,'--image-root',images,
          '--vision-config',vision,'--motion-config',motion,'--scan-timeout',s['scan'],
          '--motion-timeout',s['motion'],'--probe-timeout',s['probe'],'--adoption-threshold',s['score'])
    ready = call(RuntimeReadiness, '/sorting/runtime_readiness', s['web'])
    if review:
        require(pending()[0] == 'needs_review', '旧批次未进入核对状态')
        print('旧批次需先在网页核对关闭，不会自动续跑。')
    else:
        require(ready.ready, '系统未就绪：' + str(ready.devices))
    start('sorting_backend','serve','--database',db,'--image-root',images,'--static-root',web,
          '--host','127.0.0.1','--port','8765','--allowed-origin',url,'--ros-timeout',s['web'],
          extra={'SORTING_PAGE_SECRET':secret.read_text().strip()})
    wait_for(http_ready, 30, '工作台')
    print('工作台：' + url + '/  │  请在网页申请控制权并启动批次。')
    print('请保持本窗口连接。关闭前先在网页停止并确认设备静止，再按 Ctrl+C。')
    while True:
        guard()
        time.sleep(1)


def shutdown(node):
    if 'sorting_coordinator' in children and children['sorting_motion'].poll() is None:
        # Freeze admission before Web disconnect. This does not cancel a moving arm.
        import rclpy
        from std_srvs.srv import Trigger
        try:
            client = node.create_client(Trigger, '/sorting/motion_stop')
            if not client.wait_for_service(timeout_sec=2):
                raise RuntimeError('motion_stop 不可用')
            result = client.call_async(Trigger.Request())
            rclpy.spin_until_future_complete(node, result, timeout_sec=3)
            if not result.done() or not result.result().success:
                raise RuntimeError('无法确认动作准入已关闭')
        except Exception as error:
            print('请现场确认机械臂状态：', error)
    # Children have separate sessions: terminal signals never interrupt a servo sequence.
    for name, proc in reversed(children.items()):
        if proc.poll() is not None:
            continue
        if name == 'sorting_coordinator':
            print('网页已关闭，等待控制租约到期和当前动作收尾…')
            while proc.poll() is None:
                try:
                    state, live = pending()
                except sqlite3.Error as error:
                    print('数据库无法核对，等待协调器安全退出：', error)
                    break
                if not live and state not in ('running','stopping'):
                    break
                time.sleep(1)
        print('退出', name)
        proc.send_signal(signal.SIGINT)
        proc.wait()  # Never force-kill an actuator or automatically replay a task.


def main():
    parser = argparse.ArgumentParser(description='RobotArm 实机工作台（不自动发起抓取）')
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--check', action='store_true', help='检查文件，不启动服务、不操作设备')
    options.add_argument('--setup', action='store_true', help='重新记录现场确认和参数')
    args = parser.parse_args()
    require(os.environ.get('ROS_DOMAIN_ID') == '83' and os.environ.get('ROS_LOCALHOST_ONLY') == '1', 'ROS 环境不匹配')
    for p in [*programs.values(), helper]:
        require(os.access(p, os.X_OK), '缺少可执行文件 ' + str(p))
    require((web/'index.html').is_file() and (web/'console-config.json').is_file(), '缺少工作台构建产物')
    vp, mp = [app / 'config' / (n + '.task17.json') for n in ('vision','motion')]
    source = [digest(vp), digest(mp)]
    v, data = profiles(vp, mp, False)
    require(v.data['camera'] == '/dev/video0', '现场相机配置已变更')
    if args.check:
        print('文件、原标定配置匹配、模型摘要检查通过；没有启动任何服务。')
        if not settings.exists():
            print('首次运行仍须现场核验并填写参数。')
            return
    else:
        require(sys.stdin.isatty(), '需要交互终端，请使用 ssh -t')
        run.mkdir(exist_ok=True)
        lock = (run/'launcher.lock').open('a')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',8765))
        conflicts = subprocess.run(['pgrep','-af',r'(^|/| )(sorting_(motion|vision|coordinator|backend|software|substitute)|dofbot_server|joint-panel|dofbot_garbage_yolov5)( |/|$)'], capture_output=True)
        require(conflicts.returncode == 1, '发现已有控制程序或进程检查失败，请先现场检查：' + conflicts.stdout.decode())
        require(Path('/dev/video0').is_char_device(), '未找到 /dev/video0')
        busy = subprocess.run(['fuser','/dev/video0'], capture_output=True)
        require(busy.returncode == 1 and not busy.stderr, '相机占用或检查失败：' + busy.stdout.decode() + busy.stderr.decode())
        if args.setup or not settings.exists():
            configure(v, data, source)
    s = json.loads(settings.read_text())
    require(s['source'] == source and s['profiles'] == [digest(vision),digest(motion)], '标定或配置已变化，须 --setup 重新核验')
    v, _ = profiles(vision, motion, True)
    validate(s, v)
    if v.calibration.version == BOARD_FOCUS_VERSION:
        s['sharp'] = max(BOARD_FOCUS_MIN, s['sharp'])
        print(f"多区域参考线清晰度：至少两区，实际下限 {s['sharp']:g}（非全图方差）；请现场复核。")
    review = False
    if db.exists():
        state, live = pending()
        review = bool(state or live)
        require(not live or state, '存在未决指令，须人工检查数据库')
    if args.check:
        print('现场配置文件匹配；未决批次：', review)
        return
    print('数据与日志：',run, '\n现场参数：', {k:s[k] for k in ('format','sharp','score','scan','motion','probe','web')})
    if review:
        print('存在未关闭批次！请先现场确认设备已安全静止，再启动进行人工核对。')
    print('确认标定与摆位未变、现场已清空、无其他控制程序、设备静止、可立即断电。')
    require(input('输入 START 启动真实服务（不自动抓取）：').strip() == 'START', '已取消')
    images.mkdir(exist_ok=True)
    if not db.exists():
        require(not secret.exists(), '历史数据库缺失，请先检查运行目录，禁止创建新库绕过未决任务')
        initialize_database(db)
    if not secret.exists():
        secret.write_text(secrets.token_hex(32))
    import rclpy
    from rclpy.signals import SignalHandlerOptions
    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    node = rclpy.create_node('robotarm_launch_check')
    def stop(signum, frame):
        global stopping
        stopping = True
        if signum == signal.SIGHUP:
            # SSH loss must not interrupt cleanup on a dead terminal.
            with (run / 'disconnect.log').open('ab') as log:
                os.dup2(log.fileno(), 1)
                os.dup2(log.fileno(), 2)
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
        signal.signal(sig, stop)
    try:
        launch(node, s, review)
    finally:
        shutdown(node)
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('结束运行。')
    except BlockingIOError:
        sys.exit('已有实机启动器在运行。')
    except (EOFError, ValueError, KeyError, OSError, RuntimeError, sqlite3.Error) as exc:
        sys.exit('已停止：' + str(exc))
PY
