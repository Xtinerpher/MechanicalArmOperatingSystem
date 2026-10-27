import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / 'scripts/deploy.sh'
SOURCE = 'remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/pkg/package.xml'


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.root = self.folder / 'runtime'

    def archive(self, version='v0.1.0', failure='', extra=None):
        manifest = {'version': version, 'commit': '1' * 40, 'tested_commit': '1' * 40,
                    'ros_distro': 'humble', 'architecture': 'aarch64', 'kind': 'atlas-source'}
        # This fixture replaces the external Atlas boundary; it never imports ROS.
        check = f'#!/bin/bash\nset -eu\nif [[ "$2" == "{failure}" ]]; then exit 7; fi\nprintf "checked %s\\n" "$2"\n'
        if failure == 'marker':
            check += 'if [[ "$2" == full ]]; then mkdir "$1/../.validated"; fi\n'
        if failure == 'permission':
            check += 'if [[ "$2" == smoke ]]; then chmod a-w "$1/.."; fi\n'
        entries = {'manifest.json': json.dumps(manifest),
                   'workspace/src/pkg/package.xml': '<package/>',
                   'tools/atlas/checks.sh': check, 'tools/ci/model_smoke.py': '# Fixture\n'}
        entries.update(extra or {})
        archive = self.folder / f'arm-{version}.tar.gz'
        with tarfile.open(archive, 'w:gz') as tar:
            for name, data in entries.items():
                info = tarfile.TarInfo(name)
                info.size = len(data.encode())
                tar.addfile(info, io.BytesIO(data.encode()))
        checksum = archive.with_suffix('.sha256')
        checksum.write_text(f'{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n')
        return archive, checksum

    def run_cli(self, *args, success=True):
        result = subprocess.run(['bash', str(CLI), *map(str, args), '--root', str(self.root)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result

    def install(self, version='v0.1.0', failure='', success=True):
        archive, checksum = self.archive(version, failure)
        return self.run_cli('install', '--archive', archive, '--checksum', checksum,
                            '--confirm-idle', success=success)

    def test_dry_run_does_not_create_runtime_directory(self):
        archive, checksum = self.archive()
        self.run_cli('install', '--archive', archive, '--checksum', checksum, '--dry-run')
        self.assertFalse(self.root.exists())

    def test_two_versions_and_rollback_preserve_both_installations(self):
        self.install()
        self.install('v0.2.0')
        self.assertEqual((self.root / 'current').resolve().name, 'v0.2.0')
        self.assertEqual((self.root / 'previous').resolve().name, 'v0.1.0')
        self.run_cli('rollback', '--to', 'v0.1.0', '--confirm-idle')
        self.assertEqual((self.root / 'current').resolve().name, 'v0.1.0')
        self.assertEqual((self.root / 'previous').resolve().name, 'v0.2.0')
        self.assertTrue((self.root / 'releases/v0.2.0/.validated').is_file())

    def test_failed_build_does_not_switch_current(self):
        self.install()
        self.install('v0.2.0', failure='full', success=False)
        self.assertEqual((self.root / 'current').resolve().name, 'v0.1.0')
        self.assertFalse((self.root / 'releases/v0.2.0/.validated').exists())
        self.assertTrue((self.root / 'logs/v0.2.0-full.log').exists())

    def test_failed_post_switch_smoke_restores_current(self):
        self.install()
        self.install('v0.2.0', failure='smoke', success=False)
        self.assertEqual((self.root / 'current').resolve().name, 'v0.1.0')
        self.assertFalse((self.root / 'previous').exists())
        self.assertFalse((self.root / 'releases/v0.2.0/.validated').exists())

    def test_failed_first_activation_leaves_no_current(self):
        self.install(failure='smoke', success=False)
        self.assertFalse((self.root / 'current').exists())

    def test_failed_validation_marker_does_not_leave_new_version_active(self):
        self.install()
        self.install('v0.2.0', failure='marker', success=False)
        self.assertEqual((self.root / 'current').resolve().name, 'v0.1.0')

    @unittest.skipIf(os.geteuid() == 0, 'Root bypasses permission bits')
    def test_marker_write_permission_error_restores_previous_version(self):
        self.install()
        candidate = self.root / 'releases/v0.2.0'
        try:
            self.install('v0.2.0', failure='permission', success=False)
            self.assertEqual((self.root / 'current').resolve().name, 'v0.1.0')
            self.assertFalse((candidate / '.validated').exists())
        finally:
            if candidate.exists():
                candidate.chmod(0o755)

    def test_bad_checksum_is_rejected_before_any_runtime_writes(self):
        archive, checksum = self.archive()
        checksum.write_text(f'{"0" * 64}  {archive.name}\n')
        self.run_cli('install', '--archive', archive, '--checksum', checksum, '--confirm-idle', success=False)
        self.assertFalse(self.root.exists())

    def test_archive_traversal_and_unexpected_files_are_rejected(self):
        for name in ['workspace/src/../../../escaped', '/tmp/escaped', 'tools/unreviewed.sh']:
            with self.subTest(name=name):
                archive, checksum = self.archive(extra={name: 'bad'})
                self.run_cli('install', '--archive', archive, '--checksum', checksum, '--dry-run', success=False)
                self.assertFalse(self.root.exists())

    def test_existing_version_and_missing_idle_ack_are_rejected(self):
        archive, checksum = self.archive()
        self.run_cli('install', '--archive', archive, '--checksum', checksum, success=False)
        self.install()
        self.install(success=False)

    def test_symlink_members_are_rejected(self):
        archive, checksum = self.archive()
        with tarfile.open(self.folder / 'malicious.tar', 'w') as tar:
            info = tarfile.TarInfo('workspace/src/escape')
            info.type = tarfile.SYMTYPE
            info.linkname = '/tmp'
            tar.addfile(info)
        archive = self.folder / 'malicious.tar'
        checksum.write_text(f'{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n')
        self.run_cli('install', '--archive', archive, '--checksum', checksum, '--dry-run', success=False)
        self.assertFalse(self.root.exists())

    def test_concurrent_deployment_is_rejected(self):
        self.root.mkdir()
        with (self.root / '.deploy.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.install(success=False)
        self.assertFalse((self.root / 'current').exists())

    def test_unknown_rollback_version_is_rejected(self):
        self.run_cli('rollback', '--to', 'v0.9.0', '--confirm-idle', success=False)


class SourcePackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        for name in ['scripts/delivery.py', 'scripts/atlas/checks.sh', 'scripts/ci/model_smoke.py']:
            target = self.repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, target)
        source = self.repo / SOURCE
        source.parent.mkdir(parents=True)
        source.write_text('<package/>')
        self.git('init', '-q', '--initial-branch=main')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'Workflow test')
        self.tested = self.commit()
        self.evidence = 'docs/test-records/2026-10-26-1-fixture.md'
        record = self.repo / self.evidence
        record.parent.mkdir(parents=True)
        record.write_text(f'Commit: {self.tested}\nSoftware result: passed\n')

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.repo, stderr=subprocess.PIPE).decode().strip()

    def commit(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'test: record fixture')
        return self.git('rev-parse', 'HEAD')

    def package(self, success=True):
        self.git('tag', 'v0.1.0')
        result = subprocess.run(['python3', 'scripts/delivery.py', 'package', '--ref', 'v0.1.0',
                                 '--evidence', self.evidence], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)

    def test_package_excludes_machine_home_and_records_tested_commit(self):
        private = self.repo / 'remote-robotic-arm/.ssh/id_rsa'
        private.parent.mkdir(parents=True)
        private.write_text('fixture-private-key-not-a-real-key')
        commit = self.commit()
        self.package()
        with tarfile.open(self.repo / 'dist/arm-v0.1.0.tar.gz') as tar:
            self.assertFalse(any('.ssh' in p for p in tar.getnames()))
            manifest = json.load(tar.extractfile('manifest.json'))
            self.assertEqual(manifest['tested_commit'], self.tested)
            self.assertEqual(manifest['commit'], commit)

    def test_release_rejects_code_changed_after_the_atlas_record(self):
        (self.repo / SOURCE).write_text('<package>changed after test</package>')
        self.commit()
        self.package(success=False)
