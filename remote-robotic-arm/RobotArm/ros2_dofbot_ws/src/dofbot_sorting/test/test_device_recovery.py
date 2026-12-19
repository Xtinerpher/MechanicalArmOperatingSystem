import errno
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from test_motion import FakeActuator, motion_config
from dofbot_sorting.arm_device import ArmLibActuator, protect_writes
from dofbot_sorting.motion import MotionExecutor


class RecoveryTests(unittest.TestCase):
    @patch('time.sleep')
    def test_three_entry_points_and_uncertain_transfer(self, sleep):
        for name, args in [('write', (1, 90, 500)), ('write6', (90,)*6+(500,)),
                           ('write6_array', ([90]*6, 500))]:
            bus = Mock()
            arm = SimpleNamespace(bus=bus)
            def send(*args):
                try:
                    if name != 'write':
                        arm.bus.write_i2c_block_data(21, 30, [1, 2])
                    arm.bus.write_i2c_block_data(21, 17 if name == 'write' else 29, [1, 2])
                except OSError:
                    pass  # Arm_Lib swallows the error.
            attr = 'Arm_serial_servo_' + name
            setattr(arm, attr, send)
            protect_writes(arm, Mock(), lambda: False)
            write = bus.write_i2c_block_data
            write.side_effect = [OSError(errno.ENXIO, 'NACK'), None, None]
            getattr(arm, attr)(*args)
            self.assertEqual(write.call_count, 2 if name == 'write' else 3)
            write.reset_mock()
            write.side_effect = ([None] if name != 'write' else []) + [OSError(errno.EIO, 'unknown')]
            with self.assertRaises(OSError):
                getattr(arm, attr)(*args)
            self.assertEqual(write.call_count, 1 if name == 'write' else 2)
            write.reset_mock()
            write.side_effect = OSError(errno.ENXIO, 'NACK')
            with self.assertRaises(OSError):
                getattr(arm, attr)(*args)
            self.assertEqual(write.call_count, 3)

    @patch('time.sleep')
    def test_read_retry(self, sleep):
        read = Mock(side_effect=[None, float('nan'), 90, 90, 90, 90, 90, 20])
        ArmLibActuator(arm=SimpleNamespace(Arm_serial_servo_read=read), move_duration_ms=500)
        self.assertEqual(read.call_count, 8)

    @patch('time.sleep')
    def test_inspection_before_recovery_and_no_replay(self, sleep):
        arm = FakeActuator()
        arm.readback = (80, 90, 90, 90, 90, 20)
        ex = MotionExecutor(None, arm, motion_config(), guard_scans=True)
        ex.request_stop()
        with self.assertRaises(ValueError):
            ex.service_pose('recover', 'bad')
        ex.service_pose('inspect', 'a')
        self.assertFalse(arm.poses)
        ex.service_pose('recover', 'a')
        self.assertEqual(len(arm.poses), 2)
        self.assertFalse(ex._stop_requested)
        with self.assertRaises(ValueError):
            ex.service_pose('recover', 'a')
        arm.readback = (80, 90, 90, 90, 90, 130)
        ex.service_pose('inspect', 'b')
        with self.assertRaises(ValueError):
            ex.service_pose('recover', 'b')
        self.assertEqual(len(arm.poses), 2)

    @patch('time.sleep')
    def test_transient_deviation_only_rechecks_does_not_repeat_write(self, sleep):
        arm = FakeActuator()
        ex = MotionExecutor(None, arm, motion_config(), guard_scans=True)
        arm.read_joints = Mock(side_effect=[(88,90,90,90,90,20), (90,90,90,90,90,20)])
        ex._pose('id', (90,90,90,90,90,20), 500, 'returning_to_observe', None, tolerance=1)
        self.assertEqual(len(arm.poses), 1)
        self.assertEqual(arm.read_joints.call_count, 2)

    def test_recovery_requires_fresh_unchanged_state(self):
        arm = FakeActuator()
        ex = MotionExecutor(None, arm, motion_config(), guard_scans=True)
        ex.service_pose('inspect', 'a')
        arm.readback = (80,90,90,90,90,20)
        with self.assertRaises(ValueError):
            ex.service_pose('recover', 'a')
        self.assertTrue(ex._stop_requested)
        ex.service_pose('inspect', 'b')
        ex.request_stop()
        with self.assertRaises(ValueError):
            ex.service_pose('recover', 'b')
        self.assertFalse(arm.poses)

    def test_ros_device_recovery_with_substitute_actuator(self):
        import importlib.util
        if not importlib.util.find_spec('rclpy'):
            self.skipTest('requires ROS')
        import rclpy
        from rclpy.context import Context
        from rclpy.executors import MultiThreadedExecutor
        from dofbot_info.srv import BatchControl
        from dofbot_sorting.ros_client import SortingClient
        from dofbot_sorting.ros_motion import MotionActionNode
        from dofbot_sorting.ros_backend import create_control_node
        from dofbot_sorting.control import CoordinatorControl
        from dofbot_sorting.storage import Store, initialize_database
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from threading import Thread, Lock
        from time import monotonic_ns
        from uuid import uuid4
        import sqlite3
        ns = 'device_test_' + uuid4().hex
        ctx = Context()
        rclpy.init(context=ctx)
        self.addCleanup(ctx.shutdown)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'test.sqlite'
        initialize_database(path)
        arm = FakeActuator()
        arm.readback = (80,90,90,90,90,20)
        with patch('dofbot_sorting.runtime_config.load_motion', return_value=(motion_config(), 'fixture', {})):
            node = MotionActionNode(context=ctx, namespace=ns, kinematics=Mock(), actuator=arm,
                                    execution_mode='real', profile_path='mock')
        self.addCleanup(node.destroy_node)
        node.request_stop()
        bridge = SortingClient(context=ctx, namespace=ns)
        self.addCleanup(bridge.close)
        probe = SimpleNamespace(mode='real', motion_sha256='fixture', client=bridge,
                                device_client=bridge.node.create_client(BatchControl, 'service_pose'),
                                scheduler=SimpleNamespace(_worker=Lock(), fault=''),
                                transport=SimpleNamespace(client=bridge))
        control = CoordinatorControl(Store(path), probe=probe, lease_seconds=30)
        control.session('claim', 'page')
        server = create_control_node(control, context=ctx, namespace=ns)
        self.addCleanup(server.destroy_node)
        spin = MultiThreadedExecutor(num_threads=3, context=ctx)
        spin.add_node(node)
        spin.add_node(server)
        thread = Thread(target=spin.spin, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(spin.shutdown)
        web = SortingClient(context=ctx, namespace=ns)
        self.addCleanup(web.close)
        endpoint = web.node.create_client(BatchControl, 'device_control')
        def call(action, ticket='', page='page'):
            request = BatchControl.Request(session_id=page, action=action, request_id=uuid4().hex,
                                           batch_id=str(monotonic_ns()), review_note=ticket)
            return web._call(endpoint, request, 5)
        self.assertFalse(call('inspect', page='reader').accepted)
        first = call('inspect')
        self.assertTrue(first.accepted, first.reason)
        self.assertFalse(arm.poses)
        result = call('recover', first.request_id)
        self.assertTrue(result.accepted, result.reason)
        self.assertFalse(call('recover', first.request_id).accepted)
        self.assertEqual(len(arm.poses), 2)
        db = sqlite3.connect(server.device.path)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT count(*) FROM device_events WHERE kind='result'").fetchone()[0], 2)
