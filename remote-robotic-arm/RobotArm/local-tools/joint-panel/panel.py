"""Six-servo local control panel; startup does not send hardware commands."""
import contextlib
import io
import json
import math
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

LIMITS = (180, 180, 180, 180, 270, 180)

class Controls:
    def __init__(self, arm):
        self.arm = arm
        self.torque = None

    def invoke(self, method, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = method(*args)
        if 'error' in output.getvalue().lower():
            raise RuntimeError(output.getvalue().strip())
        return result

    def read(self):
        values = []
        for i, limit in enumerate(LIMITS, 1):
            value = self.invoke(self.arm.Arm_serial_servo_read, i)
            values.append(value if type(value) in (int, float) and math.isfinite(value) and 0 <= value <= limit else None)
            time.sleep(.02)
        return {'angles': values, 'torque': self.torque}

    def command(self, data):
        if data.get('action') == 'read':
            return self.read()
        if data.get('action') == 'torque':
            enabled = data.get('enabled')
            if type(enabled) is not bool:
                raise ValueError('Invalid torque value')
            self.invoke(self.arm.Arm_serial_set_torque, int(enabled))
            self.torque = enabled
            return {'torque': enabled, 'message': '扭矩指令已发送（无状态读回）'}
        if data.get('action') != 'move':
            raise ValueError('Unknown action')
        if self.torque is not True:
            raise ValueError('请先开启扭矩')
        duration = data.get('duration')
        joints = data.get('joints')
        if type(duration) is not int or not 500 <= duration <= 10000:
            raise ValueError('运行时间须为 500–10000 ms')
        if not isinstance(joints, dict) or not joints:
            raise ValueError('目标不能为空')
        for key, value in joints.items():
            if key not in ('1','2','3','4','5','6'):
                raise ValueError('Invalid joint')
            if type(value) not in (int,float) or not math.isfinite(value) or not 0 <= value <= LIMITS[int(key)-1]:
                raise ValueError('关节角度超出范围')
        if len(joints) == 6:
            self.invoke(self.arm.Arm_serial_servo_write6_array, [round(joints[str(i)]) for i in range(1,7)], duration)
        else:
            for key, value in joints.items():
                self.invoke(self.arm.Arm_serial_servo_write, int(key), round(value), duration)
        time.sleep(duration/1000)
        return {'message': '运动指令已发送，请核对实际位置', **self.read()}

def main():
    from Arm_Lib import Arm_Device
    controls = Controls(Arm_Device())
    token = secrets.token_urlsafe(32)
    page = Path(__file__).with_name('index.html').read_text().replace('__TOKEN__', token).encode()
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, data, kind='application/json; charset=utf-8'):
            body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Frame-Options', 'DENY')
            self.end_headers()
            self.wfile.write(body)
        def do_GET(self):
            self.reply(200, page, 'text/html; charset=utf-8') if self.path == '/' else self.reply(404, {})
        def do_POST(self):
            if self.path != '/api' or self.headers.get('X-Control-Token') != token:
                self.reply(403, {'error':'请刷新页面'})
                return
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 4096:
                    raise ValueError('Invalid request length')
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError('Invalid request')
                self.reply(200, controls.command(data))
            except Exception as exc:
                self.reply(400, {'error':str(exc)})
    server = HTTPServer(('127.0.0.1',8765), Handler)
    print('Joint panel: http://127.0.0.1:8765 ; no startup motion or torque commands', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == '__main__':
    main()
