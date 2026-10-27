"""Versioned source delivery. Checks never start the kinematics server or actuators."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'remote-robotic-arm/RobotArm/ros2_dofbot_ws/src/'
TOOLS = {'scripts/atlas/checks.sh': 'tools/atlas/checks.sh',
         'scripts/ci/model_smoke.py': 'tools/ci/model_smoke.py'}
VERSION = re.compile(r'v[0-9]+\.[0-9]+\.[0-9]+')


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def package(ref, evidence, output):
    if not VERSION.fullmatch(ref):
        raise ValueError('Use a milestone tag such as v0.1.0.')
    commit = git('rev-parse', '--verify', f'refs/tags/{ref}^{{commit}}').decode().strip()
    if not re.fullmatch(r'docs/test-records/\d{4}-\d{2}-\d{2}-[^/]+\.md', evidence):
        raise ValueError('Evidence must be a dated docs/test-records/*.md record.')
    record = git('show', f'{commit}:{evidence}').decode()
    match = re.search(r'^Commit: ([0-9a-f]{40})$', record, re.M)
    if not match or not re.search(r'^Software result: passed$', record, re.M):
        raise ValueError('Evidence needs Commit: <full SHA> and Software result: passed.')
    tested = match[1]
    git('merge-base', '--is-ancestor', tested, commit)
    # Recording evidence changes the commit. Require identical deployable inputs,
    # not a circular requirement that the record contain its own commit SHA.
    git('diff', '--exit-code', tested, commit, '--', SOURCE, 'scripts/atlas', 'scripts/ci',
        'scripts/delivery.py', 'scripts/deploy.sh', 'ci', 'Dockerfile.ci')
    files = git('ls-tree', '-r', '--name-only', commit, '--', SOURCE).decode().splitlines()
    if not files or not any(p.endswith('/package.xml') for p in files):
        raise ValueError('No tracked ROS sources in this tag. Review and commit the source whitelist first.')
    manifest = {'version': ref, 'commit': commit, 'tested_commit': tested,
                'ros_distro': 'humble', 'architecture': 'aarch64', 'kind': 'atlas-source',
                'evidence': evidence}
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f'arm-{ref}.tar.gz'
    with tarfile.open(archive, 'w:gz') as tar:
        entries = {p: 'workspace/src/' + p.removeprefix(SOURCE) for p in files}
        entries.update(TOOLS)
        for path, destination in sorted(entries.items()):
            # Reading blobs also refuses directory/symlink traversal on the host.
            data = git('show', f'{commit}:{path}')
            info = tarfile.TarInfo(destination)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
        data = json.dumps(manifest, indent=2).encode() + b'\n'
        info = tarfile.TarInfo('manifest.json')
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    archive.with_name(archive.name + '.sha256').write_text(
        f'{sha256(archive)}  {archive.name}\n')
    print(archive)


def inspect_archive(archive, checksum):
    expected = Path(checksum).read_text().split()
    if len(expected) != 2 or expected[1] != archive.name or not re.fullmatch(r'[0-9a-f]{64}', expected[0]):
        raise ValueError('Checksum file must describe exactly this archive.')
    actual = sha256(archive)
    if actual != expected[0]:
        raise ValueError('Archive checksum mismatch.')
    with tarfile.open(archive) as tar:
        names = set()
        total = 0
        for member in tar.getmembers():
            path = PurePosixPath(member.name)
            if (not member.isfile() or path.is_absolute() or '..' in path.parts
                    or member.name in names or str(path) != member.name):
                raise ValueError(f'Unsafe archive member: {member.name}')
            if member.name != 'manifest.json' and not member.name.startswith('workspace/src/') and member.name not in TOOLS.values():
                raise ValueError(f'Unexpected delivery input: {member.name}')
            names.add(member.name)
            total += member.size
        # The current meshes total ~63 MB; this cap rejects accidental datasets.
        if total > 512 * 1024 * 1024:
            raise ValueError('Source archive exceeds the 512 MiB delivery limit.')
        if not {'manifest.json', *TOOLS.values()}.issubset(names):
            raise ValueError('Delivery manifest or validation tools missing.')
        manifest = json.load(tar.extractfile('manifest.json'))
        if (not VERSION.fullmatch(manifest.get('version', ''))
                or manifest.get('ros_distro') != 'humble'
                or manifest.get('architecture') != 'aarch64'
                or manifest.get('kind') != 'atlas-source'
                or not re.fullmatch(r'[0-9a-f]{40}', manifest.get('commit', ''))):
            raise ValueError('Unsupported or invalid manifest.')
        if not any(n.startswith('workspace/src/') and n.endswith('/package.xml') for n in names):
            raise ValueError('ROS sources missing.')
        return manifest


@contextmanager
def locked(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / '.deploy.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError('Another deployment is running.') from error
        yield


def active(root, name='current'):
    path = root / name
    if not path.is_symlink():
        if path.exists():
            raise ValueError(f'{name} must be a managed symlink.')
        return None
    target = path.resolve()
    if target.parent != (root / 'releases').resolve() or not target.is_dir():
        raise ValueError(f'{name} points outside the managed releases or is broken.')
    return target


def point(root, name, target):
    link = root / f'.{name}.next'
    link.unlink(missing_ok=True)
    link.symlink_to(target)
    link.replace(root / name)


def checks(root, candidate, mode):
    logs = root / 'logs'
    logs.mkdir(exist_ok=True)
    with (logs / f'{candidate.name}-{mode}.log').open('a') as log:
        result = subprocess.run(['bash', str(candidate / 'tools/atlas/checks.sh'),
                                 str(candidate / 'workspace'), mode], stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        raise ValueError(f'{mode} checks failed. See {logs}; active version is preserved/restored.')


def activate(root, candidate, validated_commit=None):
    previous = active(root)
    old_previous = active(root, 'previous')
    point(root, 'current', candidate)
    try:
        checks(root, candidate, 'smoke')
        if validated_commit:
            marker = candidate / '.validated'
            if marker.exists() or marker.is_symlink():
                raise ValueError('Unexpected validation marker in new candidate.')
            marker.write_text(validated_commit + '\n')
        if previous:
            point(root, 'previous', previous)
    except (ValueError, OSError, KeyboardInterrupt):
        if previous:
            point(root, 'current', previous)
        else:
            (root / 'current').unlink()
        if old_previous:
            point(root, 'previous', old_previous)
        else:
            (root / 'previous').unlink(missing_ok=True)
        if validated_commit:
            marker = candidate / '.validated'
            if marker.is_file() and not marker.is_symlink():
                marker.unlink()
        raise
    print(f'Active software: {candidate.name}. No services or arm actions started.')


def install(args):
    archive = Path(args.archive).resolve()
    manifest = inspect_archive(archive, args.checksum)
    root = Path(args.root).resolve()
    if args.dry_run:
        print(f'Validated archive; would build and activate {manifest["version"]} under {root}. No files changed.')
        return
    if not args.confirm_idle:
        raise ValueError('Stop tasks/services and pass --confirm-idle before installing software.')
    with locked(root):
        active(root)
        releases = root / 'releases'
        releases.mkdir(exist_ok=True)
        if releases.is_symlink():
            raise ValueError('releases must be a real directory.')
        candidate = releases / manifest['version']
        if candidate.exists() or candidate.is_symlink():
            raise ValueError('Version already exists; use a new tag. Failed candidates are retained for diagnosis.')
        candidate.mkdir()
        with tarfile.open(archive) as tar:
            # inspect_archive accepted regular files only; write them explicitly.
            for member in tar.getmembers():
                target = candidate / member.name
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as source, target.open('wb') as destination:
                    shutil.copyfileobj(source, destination)
        checks(root, candidate, 'full')
        activate(root, candidate, manifest['commit'])


def rollback(args):
    if not VERSION.fullmatch(args.to):
        raise ValueError('Invalid target version.')
    root = Path(args.root).resolve()
    candidate = root / 'releases' / args.to
    if (candidate.is_symlink() or not (candidate / '.validated').is_file()
            or candidate.parent.resolve() != root / 'releases'):
        raise ValueError('Rollback target is not a validated managed version.')
    if args.dry_run:
        print(f'Would validate and activate {args.to}. No files changed.')
        return
    if not args.confirm_idle:
        raise ValueError('Stop tasks/services and pass --confirm-idle before rollback.')
    with locked(root):
        if active(root) == candidate:
            raise ValueError('Target is already current.')
        checks(root, candidate, 'smoke')
        activate(root, candidate)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    pack = commands.add_parser('package')
    pack.add_argument('--ref', required=True)
    pack.add_argument('--evidence', required=True)
    pack.add_argument('--output', default='dist')
    deploy = commands.add_parser('install')
    deploy.add_argument('--archive', required=True)
    deploy.add_argument('--checksum', required=True)
    back = commands.add_parser('rollback')
    back.add_argument('--to', required=True)
    for command in [deploy, back]:
        command.add_argument('--root', required=True)
        command.add_argument('--dry-run', action='store_true')
        command.add_argument('--confirm-idle', action='store_true')
    args = parser.parse_args()
    try:
        if args.command == 'package':
            package(args.ref, args.evidence, args.output)
        elif args.command == 'install':
            install(args)
        else:
            rollback(args)
    except (ValueError, OSError, subprocess.CalledProcessError, tarfile.TarError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
