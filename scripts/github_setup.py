"""Plan or apply selected GitHub setup steps with permission checks before writes."""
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
    parser.add_argument('--apply', action='store_true', help='Default: display plan without network access')
    parser.add_argument('--labels', action='store_true', help='Create missing labels; preserve existing labels')
    parser.add_argument('--settings', action='store_true', help='Admin: main default and delete merged remote branches')
    parser.add_argument('--require-ci', action='store_true', help='Admin: require PR and ci-gate after successful main CI')
    parser.add_argument('--release-reviewer', help='Admin: configure software-release with this GitHub username')
    args = parser.parse_args()
    if not any([args.labels, args.settings, args.require_ci, args.release_reviewer]):
        parser.error('Select --labels, --settings, --require-ci, or --release-reviewer; no implicit writes.')
    print(f'Repository: {args.repo}')
    if args.labels:
        print('Create missing labels only: ' + ', '.join(LABELS))
    if args.settings:
        print('Admin settings: default main; automatically delete merged remote branches.')
    if args.require_ci:
        print('Protection: PR required; ci-gate required; zero mandatory approvals; no force pushes/deletions.')
    if args.release_reviewer:
        print(f'Release environment reviewer: {args.release_reviewer}; release activation remains separate.')
    if not args.apply:
        print('Dry run. No network reads or writes.')
        return

    repo = f'repos/{args.repo}'
    info = json.loads(gh('api', repo))
    permissions = info.get('permissions', {})
    admin = args.settings or args.require_ci or args.release_reviewer
    # Preflight the whole request: collaborators can configure labels independently
    # without first PATCHing admin-only repository settings.
    if admin and not permissions.get('admin'):
        parser.exit(1, 'Administrator permission required. Ask the owner to run the selected admin steps. No changes made.\n')
    if args.labels and not (permissions.get('triage') or permissions.get('push') or permissions.get('admin')):
        parser.exit(1, 'Triage or write permission required for labels. No changes made.\n')

    existing = set()
    if args.labels:
        existing = set(gh('api', '--paginate', f'{repo}/labels?per_page=100', '--jq', '.[].name').decode().splitlines())
    if admin:
        gh('api', f'{repo}/branches/main')
    if args.require_ci:
        if info['default_branch'] != 'main' and not args.settings:
            parser.exit(1, 'Set main as default first or include --settings. No changes made.\n')
        sha = json.loads(gh('api', f'{repo}/commits/main'))['sha']
        runs = json.loads(gh('api', f'{repo}/actions/workflows/ci.yml/runs?branch=main&event=push&per_page=100'))['workflow_runs']
        if not any(run['head_sha'] == sha and run['conclusion'] == 'success' for run in runs):
            parser.exit(1, 'Current main must have successful CI before requiring ci-gate. No changes made.\n')
    reviewer_id = None
    if args.release_reviewer:
        reviewer_id = json.loads(gh('api', f'users/{args.release_reviewer}'))['id']

    if args.labels:
        for name, (color, description) in LABELS.items():
            if name in existing:
                print(f'Keep existing label: {name}')
            else:
                gh('label', 'create', name, '--repo', args.repo, '--color', color, '--description', description)
    if args.settings:
        gh('api', '--method', 'PATCH', repo, data={'default_branch': 'main', 'delete_branch_on_merge': True})
    if args.require_ci:
        gh('api', '--method', 'PUT', f'{repo}/branches/main/protection', data={
            'required_status_checks': {'strict': True, 'contexts': ['ci-gate']},
            'enforce_admins': True,
            # Low-risk self-review remains possible; high-risk review is a team gate.
            'required_pull_request_reviews': {'required_approving_review_count': 0,
                                               'dismiss_stale_reviews': True},
            'restrictions': None, 'required_conversation_resolution': True,
            'allow_force_pushes': False, 'allow_deletions': False})
    if args.release_reviewer:
        gh('api', '--method', 'PUT', f'{repo}/environments/software-release', data={
            'reviewers': [{'type': 'User', 'id': reviewer_id}],
            'deployment_branch_policy': {'protected_branches': True, 'custom_branch_policies': False}})
    print('Selected writes finished. Verify returned settings; GitHub plan restrictions may block individual steps.')


if __name__ == '__main__':
    main()
