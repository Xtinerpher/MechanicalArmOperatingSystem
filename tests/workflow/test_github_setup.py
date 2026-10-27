"""Exercise the setup CLI against a recording GitHub CLI fixture, without network."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
FAKE_GH = '''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
payload = json.load(sys.stdin) if '--input' in args else None
with open(os.environ['GH_CALLS'], 'a') as log:
    log.write(json.dumps({'args': args, 'data': payload}) + '\\n')
if args[0] == 'label' or '--method' in args:
    print('{}')
elif '--paginate' in args:
    print('wontfix\\nrisk:medium\\nready-for-agent')
elif '/commits/main' in args[1]:
    print(json.dumps({'sha': 'a' * 40}))
elif '/actions/workflows/' in args[1]:
    print(json.dumps({'workflow_runs': [{'head_sha': 'a' * 40, 'conclusion': os.environ.get('CI_RESULT', 'success')}]}))
elif '/branches/main' in args[1]:
    print('{}')
elif args[1].startswith('users/'):
    print('{"id": 42}')
else:
    print(json.dumps({'default_branch': 'main', 'permissions': {
        'admin': os.environ.get('GH_ADMIN') == 'true', 'push': True, 'triage': True}}))
'''


class GithubSetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        gh = self.folder / 'gh'
        gh.write_text(FAKE_GH)
        gh.chmod(0o755)
        self.log = self.folder / 'calls.jsonl'

    def run_setup(self, *args, admin=False, ci='success'):
        return subprocess.run(['python3', str(ROOT / 'scripts/github_setup.py'), *args],
                              capture_output=True, text=True,
                              env={**os.environ, 'PATH': str(self.folder) + ':' + os.environ['PATH'],
                                   'GH_CALLS': str(self.log), 'GH_ADMIN': str(admin).lower(), 'CI_RESULT': ci})

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def writes(self):
        return [call for call in self.calls() if call['args'][0] == 'label' or '--method' in call['args']]

    def test_dry_run_does_not_contact_github(self):
        result = self.run_setup('--labels', '--settings', '--require-ci')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [])

    def test_apply_requires_explicit_steps(self):
        self.assertNotEqual(self.run_setup('--apply').returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_collaborator_creates_missing_labels_without_changing_existing_labels_or_settings(self):
        result = self.run_setup('--apply', '--labels')
        self.assertEqual(result.returncode, 0, result.stderr)
        names = {call['args'][2] for call in self.writes()}
        self.assertEqual(names, {'needs-triage', 'needs-info', 'ready-for-human', 'risk:low', 'risk:high'})
        self.assertTrue(all(call['args'][0] == 'label' and '--force' not in call['args'] for call in self.writes()))

    def test_collaborator_admin_request_is_rejected_before_any_write(self):
        result = self.run_setup('--apply', '--labels', '--settings', '--require-ci')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Administrator permission required', result.stderr)
        self.assertEqual(self.writes(), [])

    def test_failed_ci_blocks_all_selected_writes(self):
        result = self.run_setup('--apply', '--settings', '--labels', '--require-ci', admin=True, ci='failure')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.writes(), [])

    def test_owner_applies_only_selected_admin_policy(self):
        result = self.run_setup('--apply', '--settings', '--require-ci', admin=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        writes = self.writes()
        self.assertEqual(len(writes), 2)
        self.assertEqual(writes[0]['data'], {'default_branch': 'main', 'delete_branch_on_merge': True})
        protection = writes[1]['data']
        self.assertEqual(protection['required_status_checks'], {'strict': True, 'contexts': ['ci-gate']})
        self.assertEqual(protection['required_pull_request_reviews']['required_approving_review_count'], 0)
        self.assertTrue(protection['enforce_admins'])

    def test_release_setup_does_not_implicitly_change_repository_or_activate_release(self):
        result = self.run_setup('--apply', '--release-reviewer', 'owner', admin=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.writes()), 1)
        self.assertEqual(self.writes()[0]['data']['reviewers'], [{'type': 'User', 'id': 42}])
