"""Offline source, Markdown, workflow and shell validation; no device imports."""
import ast
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]


def source_paths():
    names = subprocess.check_output(
        ['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], cwd=ROOT)
    return sorted({ROOT / p for p in names.decode().split('\0') if p})


def main():
    errors = []
    shell = []
    paths = source_paths()
    for path in paths:
        if not path.is_file():
            continue
        try:
            if path.suffix == '.py':
                ast.parse(path.read_text(), filename=str(path))
            elif path.suffix == '.json':
                json.loads(path.read_text())
            elif path.suffix in ['.xml', '.urdf']:
                ET.parse(path)
            elif path.suffix == '.sh':
                subprocess.run(['bash', '-n', str(path)], check=True)
                # Legacy course files are baselines; lint maintained workflow scripts.
                if path.is_relative_to(ROOT / 'scripts'):
                    shell.append(str(path))
            elif path.suffix == '.md':
                fence = None
                for line in path.read_text().splitlines():
                    match = re.match(r'^\s{0,3}(`{3,}|~{3,})', line)
                    if match:
                        marker = match[1]
                        if fence is None:
                            fence = marker
                        elif marker[0] == fence[0] and len(marker) >= len(fence):
                            fence = None
                if fence:
                    raise ValueError('Unclosed Markdown code fence')
            elif path.suffix in ['.yml', '.yaml']:
                import yaml
                # BaseLoader preserves "on" instead of interpreting it as YAML 1.1 true.
                document = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
                if '.github/workflows' in str(path):
                    if not isinstance(document, dict) or not all(k in document for k in ['on', 'jobs', 'permissions']):
                        raise ValueError('Workflow needs on, jobs, and explicit permissions')
                    for job in document['jobs'].values():
                        if 'timeout-minutes' not in job:
                            raise ValueError('Every job needs a timeout')
                        for step in job.get('steps', []):
                            action = step.get('uses', '')
                            if action and not action.startswith('./') and not re.search(r'@[0-9a-f]{40}$', action):
                                raise ValueError(f'Action must be pinned to a commit: {action}')
        except (ValueError, SyntaxError, ET.ParseError, subprocess.CalledProcessError, ImportError) as error:
            errors.append(f'{path.relative_to(ROOT)}: {error}')
    if shutil.which('shellcheck') and shell:
        result = subprocess.run(['shellcheck', '-x', '--severity=warning', *shell])
        if result.returncode:
            errors.append('ShellCheck failed')
    else:
        print('NOTICE: ShellCheck unavailable locally; GitHub fast-checks installs it.')
    if errors:
        raise SystemExit('\n'.join(errors))
    print(f'PASS: checked {len(paths)} source/documentation paths; no hardware modules imported.')


if __name__ == '__main__':
    main()
