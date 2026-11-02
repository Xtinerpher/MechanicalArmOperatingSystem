"""Check the smoke CLI using fake external ROS APIs and real OS processes."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest


ROOT = Path(__file__).resolve().parents[2]


class ModelSmokeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        modules = {
            'rclpy/__init__.py': '''
                import os
                from pathlib import Path
                import time
                callbacks = []
                def init(): pass
                def shutdown(): pass
                def spin_once(node, timeout_sec):
                    while not Path(os.environ['SMOKE_READY']).exists(): time.sleep(0.01)
                    for callback in callbacks: callback(None)
                class Node:
                    def create_subscription(self, kind, topic, callback, qos):
                        callbacks.append(callback)
                    def destroy_node(self): pass
                def create_node(name): return Node()
            ''',
            'rclpy/qos.py': '''
                class QoSProfile:
                    def __init__(self, **kwargs): pass
                class DurabilityPolicy:
                    TRANSIENT_LOCAL = 1
            ''',
            'sensor_msgs/msg.py': 'class JointState: pass',
            'std_msgs/msg.py': 'class String: pass',
            'ament_index_python/packages.py': '''
                def get_package_share_directory(name): return '.'
            ''',
        }
        for name, content in modules.items():
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(textwrap.dedent(content))
        self.command('xacro', 'pass')

    def command(self, name, content):
        path = self.root / name
        path.write_text(f'#!{sys.executable}\n' + textwrap.dedent(content))
        path.chmod(0o755)

    def run_smoke(self, child_code):
        self.command('ros2', f'''
            import signal
            import os
            from pathlib import Path
            import time
            def stop(signum, frame):
                print('process has died [pid 123, exit code {child_code}, cmd publisher].', flush=True)
                raise SystemExit(0)
            signal.signal(signal.SIGINT, stop)
            Path(os.environ['SMOKE_READY']).touch()
            print('launch ready', flush=True)
            while True: time.sleep(0.01)
        ''')
        return self.run_cli()

    def run_cli(self):
        return subprocess.run(
            [sys.executable, str(ROOT / 'scripts/ci/model_smoke.py')],
            env={**os.environ, 'PATH': str(self.root) + os.pathsep + os.environ['PATH'],
                 'PYTHONPATH': str(self.root), 'SMOKE_READY': str(self.root / 'ready')},
            capture_output=True, text=True, timeout=15,
        )

    def test_child_abort_fails_even_when_launcher_returns_zero(self):
        result = self.run_smoke(-6)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('PASS:', result.stdout)

    def test_requested_sigint_is_accepted_after_publications(self):
        result = self.run_smoke(-2)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PASS:', result.stdout)

    def test_child_shutdown_exception_is_not_an_expected_sigint(self):
        result = self.run_smoke(1)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('PASS:', result.stdout)

    def test_sigint_before_shutdown_is_a_child_failure(self):
        self.command('ros2', '''
            import os
            from pathlib import Path
            import signal
            import time
            signal.signal(signal.SIGINT, lambda *_: exit(0))
            print('process has died [pid 123, exit code -2, cmd publisher].', flush=True)
            Path(os.environ['SMOKE_READY']).touch()
            while True: time.sleep(0.01)
        ''')
        result = self.run_cli()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('PASS:', result.stdout)

    def test_clean_shutdown_passes_after_launcher_finishes(self):
        self.command('ros2', '''
            import os
            from pathlib import Path
            import signal
            import time
            def stop(signum, frame):
                print('process has finished cleanly [pid 123]', flush=True)
                raise SystemExit(0)
            signal.signal(signal.SIGINT, stop)
            Path(os.environ['SMOKE_READY']).touch()
            while True: time.sleep(0.01)
        ''')
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertLess(result.stdout.index('finished cleanly'), result.stdout.index('PASS:'))

    def test_unresponsive_launcher_fails_after_forced_cleanup(self):
        self.command('ros2', '''
            import os
            from pathlib import Path
            import signal
            import time
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            Path(os.environ['SMOKE_READY']).touch()
            while True: time.sleep(0.01)
        ''')
        result = self.run_cli()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('SIGKILL', result.stderr)
        self.assertNotIn('PASS:', result.stdout)


if __name__ == '__main__':
    unittest.main()
