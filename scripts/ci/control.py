"""Select ROS checks from the actual GitHub event and changed paths."""
import argparse
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
ROS_INPUTS = ('remote-robotic-arm/RobotArm/ros2_dofbot_ws/',
              'remote-robotic-arm/RobotArm/Camera_Cal/config/', 'scripts/ci/', 'ci/',
              'tests/workflow/test_ci.py', 'tests/workflow/test_sorting_package.py',
              'requirements-backend-test.txt', 'Dockerfile.ci', '.dockerignore', '.github/workflows/ci.yml')


def changed_paths(event, name):
    if name == 'workflow_dispatch':
        return ['Dockerfile.ci']
    if name == 'pull_request':
        base, head = event['pull_request']['base']['sha'], event['pull_request']['head']['sha']
        revision = f'{base}...{head}'
    else:
        base, head = event.get('before', ''), event.get('after', 'HEAD')
        if not base or set(base) == {'0'}:
            return subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0')
        revision = f'{base}..{head}'
    # Renames must expose the removed path too, including moves out of src/.
    return subprocess.check_output(['git', 'diff', '--no-renames', '--name-only', '-z', revision], cwd=ROOT).decode().split('\0')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['changes'])
    args = parser.parse_args()
    if args.command == 'changes':
        paths = changed_paths(json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text()),
                              os.environ['GITHUB_EVENT_NAME'])
        relevant = any(p.startswith(ROS_INPUTS) for p in paths)
        enabled = os.environ.get('ROS_CI_ENABLED') == 'true' or os.environ.get('RUN_ROS') == 'true'
        selected = relevant and enabled
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            output.write(f'ros={str(selected).lower()}\n')
        print(f'ROS inputs changed: {relevant}; ROS checks enabled: {enabled}; selected: {selected}')
        if relevant and not enabled:
            print('NOTICE: ROS CI is not enabled. This run provides fast-check evidence only.')
        summary = os.environ.get('GITHUB_STEP_SUMMARY')
        if summary:
            reason = 'selected' if selected else ('not enabled; fast checks only' if relevant else 'N/A: no ROS inputs changed')
            with open(summary, 'a') as stream:
                stream.write(f'ROS checks: {reason}. Atlas/native-library acceptance remains manual.\n')


if __name__ == '__main__':
    main()
