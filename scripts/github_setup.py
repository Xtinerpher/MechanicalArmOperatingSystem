"""Review/apply GitHub labels and repository policy, without handling credentials."""
import argparse
import json
import subprocess

LABELS = {
    'needs-triage': ('ededed', 'Awaiting initial triage'),
    'needs-info': ('d876e3', 'Needs reproduction or environment information'),
    'ready-for-agent': ('0e8a16', 'Scoped software work ready for an agent'),
    'ready-for-human': ('fbca04', 'Needs human decision or hardware work'),
    'wontfix': ('ffffff', 'Deliberately not planned'),
    'risk:low': ('0e8a16', 'Documentation, read-only tools or tests'),
    'risk:medium': ('fbca04', 'ROS, vision or other non-actuator behavior'),
    'risk:high': ('b60205', 'Motion/safety: independent review and Atlas evidence'),
}


def gh(*args, data=None):
    command = ['gh', *args]
    if data is not None:
        command += ['--input', '-']
    return subprocess.check_output(command, input=None if data is None else json.dumps(data).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', default='Xtinerpher/MechanicalArmOperatingSystem')
    parser.add_argument('--apply', action='store_true', help='Default is a local plan only')
    parser.add_argument('--require-ci', action='store_true', help='Only after a successful main CI run')
    parser.add_argument('--release-reviewer', help='GitHub username; required to configure the release Environment')
    args = parser.parse_args()
    print(f'Repository: {args.repo}; default branch: main; delete merged branches: yes')
    print('Labels: ' + ', '.join(LABELS))
    print('Protection:', 'PR required, ci-gate required, no force/direct pushes' if args.require_ci else 'deferred until CI succeeds')
    print('Release environment:', args.release_reviewer or 'deferred; RELEASE_ENABLED remains false')
    if not args.apply:
        print('Dry run. No network writes.')
        return
    repo = f'repos/{args.repo}'
    gh('api', f'{repo}/branches/main')
    if args.require_ci:
        info = json.loads(gh('api', repo))
        if info['default_branch'] != 'main':
            raise SystemExit('Set main as default in a separate initial setup before requiring CI.')
        sha = json.loads(gh('api', f'{repo}/commits/main'))['sha']
        runs = json.loads(gh('api', f'{repo}/actions/workflows/ci.yml/runs?branch=main&event=push&per_page=100'))['workflow_runs']
        if not any(run['head_sha'] == sha and run['conclusion'] == 'success' for run in runs):
            raise SystemExit('Current main must have a successful CI workflow before enabling the required check.')
    gh('api', '--method', 'PATCH', repo, data={'default_branch': 'main', 'delete_branch_on_merge': True})
    for name, (color, description) in LABELS.items():
        gh('label', 'create', name, '--repo', args.repo, '--color', color, '--description', description, '--force')
    if args.require_ci:
        gh('api', '--method', 'PUT', f'{repo}/branches/main/protection', data={
            'required_status_checks': {'strict': True, 'contexts': ['ci-gate']},
            'enforce_admins': True,
            # Low-risk self-review remains possible; high-risk independent review is a team policy.
            'required_pull_request_reviews': {'required_approving_review_count': 0,
                                               'dismiss_stale_reviews': True},
            'restrictions': None, 'required_conversation_resolution': True,
            'allow_force_pushes': False, 'allow_deletions': False})
    if args.release_reviewer:
        user_id = json.loads(gh('api', f'users/{args.release_reviewer}'))['id']
        gh('api', '--method', 'PUT', f'{repo}/environments/software-release', data={
            'reviewers': [{'type': 'User', 'id': user_id}],
            'deployment_branch_policy': {'protected_branches': True, 'custom_branch_policies': False}})
        print('Environment configured. Enable RELEASE_ENABLED only after the manual delivery rehearsal.')
    print('Applied. Check repository settings; permissions/features depend on your GitHub plan.')


if __name__ == '__main__':
    main()
