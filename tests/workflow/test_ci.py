import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

import yaml

ROOT = Path(__file__).resolve().parents[2]


class GateTests(unittest.TestCase):
    def test_actual_required_job_rejects_failed_cancelled_or_unexpected_skips(self):
        workflow = yaml.load((ROOT / '.github/workflows/ci.yml').read_text(), Loader=yaml.BaseLoader)
        script = workflow['jobs']['ci-gate']['steps'][0]['run']
        cases = [('success', 'success', 'true', True),
                 ('success', 'skipped', 'false', True),
                 ('success', 'skipped', 'true', False),
                 ('success', 'failure', 'true', False),
                 ('success', 'cancelled', 'true', False),
                 ('failure', 'skipped', 'false', False),
                 ('cancelled', 'skipped', '', False),
                 ('success', 'failure', 'false', False),
                 ('success', 'skipped', '', False)]
        with tempfile.TemporaryDirectory() as folder:
            for fast, ros, selected, passed in cases:
                with self.subTest(fast=fast, ros=ros, selected=selected):
                    result = subprocess.run(['bash', '-e', '-c', script], capture_output=True, env={
                        **os.environ, 'FAST': fast, 'ROS': ros, 'SELECTED': selected,
                        'GITHUB_STEP_SUMMARY': folder + '/summary'})
                    self.assertEqual(result.returncode == 0, passed, result.stderr)

    def test_ros_container_runtime_uses_cached_schema_without_network(self):
        script = (ROOT / 'scripts/ci/run_ros.sh').read_text()
        self.assertIn('docker run --rm --network none', script)
        self.assertNotIn('docker run --rm --network bridge', script)


class ChangeSelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        (self.repo / 'scripts/ci').mkdir(parents=True)
        shutil.copy(ROOT / 'scripts/ci/control.py', self.repo / 'scripts/ci/control.py')
        self.git('init', '-q', '--initial-branch=main')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'Workflow test')
        self.base = self.commit('README.md', '# Example\n')

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.repo, stderr=subprocess.PIPE).decode().strip()

    def commit(self, name, content):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        self.git('add', '.')
        self.git('commit', '-qm', 'test: change fixture')
        return self.git('rev-parse', 'HEAD')

    def select(self, event, name='pull_request', enabled='true', force='false'):
        event_path = self.repo / 'event.json'
        event_path.write_text(json.dumps(event))
        output = self.repo / 'output'
        output.unlink(missing_ok=True)
        subprocess.run(['python3', 'scripts/ci/control.py', 'changes'], cwd=self.repo, check=True,
                       capture_output=True, env={**os.environ, 'GITHUB_EVENT_PATH': str(event_path),
                       'GITHUB_EVENT_NAME': name, 'GITHUB_OUTPUT': str(output),
                       'ROS_CI_ENABLED': enabled, 'RUN_ROS': force})
        return output.read_text().strip()

    def test_docs_pr_skips_ros(self):
        head = self.commit('docs/guide.md', '# Guide\n')
        self.assertEqual(self.select({'pull_request': {'base': {'sha': self.base}, 'head': {'sha': head}}}), 'ros=false')

    def test_sorting_interfaces_application_dependencies_and_tools_select_ros(self):
        for path in [
            'requirements-backend-test.txt',
            'remote-robotic-arm/RobotArm/Camera_Cal/config/dp.bin',
            'remote-robotic-arm/RobotArm/Camera_Cal/config/XYT_config.txt',
            'remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_garbage_yolov5/package.xml',
            'remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_info/action/Motion.action',
            'remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/package.xml',
            'remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/setup.py',
            'remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_sorting/dofbot_sorting/ros_client.py',
            'ci/ros-schema/catalog.xml', 'scripts/ci/ros_checks.sh',
            'tests/workflow/test_ci.py', 'Dockerfile.ci',
        ]:
            with self.subTest(path=path):
                before = self.git('rev-parse', 'HEAD')
                head = self.commit(path, 'changed check input\n')
                self.assertEqual(self.select({'before': before, 'after': head}, 'push'), 'ros=true')

    def test_source_push_selects_ros_including_deletions(self):
        head = self.commit('remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/pkg/package.xml', '<package/>')
        event = {'before': self.base, 'after': head}
        self.assertEqual(self.select(event, 'push'), 'ros=true')
        self.git('rm', 'remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/pkg/package.xml')
        self.git('commit', '-qm', 'test: delete source')
        self.assertEqual(self.select({'before': head, 'after': self.git('rev-parse', 'HEAD')}, 'push'), 'ros=true')

    def test_manual_rehearsal_and_disabled_rollout(self):
        self.assertEqual(self.select({}, 'workflow_dispatch', enabled='false'), 'ros=false')
        self.assertEqual(self.select({}, 'workflow_dispatch', enabled='false', force='true'), 'ros=true')

    def test_rename_out_of_ros_tree_still_selects_ros(self):
        source = 'remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/pkg/package.xml'
        before = self.commit(source, '<package/>')
        self.git('mv', source, 'old-package.xml')
        self.git('commit', '-qm', 'test: move source outside workspace')
        self.assertEqual(self.select({'before': before, 'after': self.git('rev-parse', 'HEAD')}, 'push'), 'ros=true')

    def test_unknown_diff_fails_instead_of_skipping(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.select({'before': 'a' * 40, 'after': self.base}, 'push')


class SourceBoundaryTests(unittest.TestCase):
    def test_ros_package_manifest_places_test_dependencies_before_group_membership(self):
        package = ET.parse(ROOT / 'remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_info/package.xml')
        tags = [element.tag for element in package.getroot()]
        self.assertLess(tags.index('test_depend'), tags.index('member_of_group'))

    def test_machine_state_is_ignored_but_ros_sources_remain_visible(self):
        for name in ['remote-robotic-arm/.ssh/id_rsa', 'remote-robotic-arm/.bash_history',
                     'remote-robotic-arm/dlib/CMakeLists.txt',
                     'remote-robotic-arm/RobotArm/ros2_dofbot_ws/install/setup.bash', '.env',
                     '.codex/settings.json']:
            result = subprocess.run(['git', 'check-ignore', '-q', name], cwd=ROOT)
            self.assertEqual(result.returncode, 0, name)
        source = 'remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/dofbot_moveit/package.xml'
        self.assertNotEqual(subprocess.run(['git', 'check-ignore', '-q', source], cwd=ROOT).returncode, 0)
