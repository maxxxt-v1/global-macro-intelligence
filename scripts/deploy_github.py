"""Deploy an independent export to an authorized GitHub repository.

Requires gh login with repository, workflow, Actions-secret and Pages administration
permissions. This never changes the Manus project's Git remote or global git config.
Example: python scripts/deploy_github.py --repo USER/global-macro-intelligence
Create a new PUBLIC repo only with both --create and --public (explicit consent).
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = ('.github', 'pipeline', 'config', 'frontend', 'fixtures', 'tests', 'scripts', 'docs', 'data')
FILES = ('README.md', 'requirements.txt', '.gitignore', '.env.example', 'package.json', 'pyrightconfig.json')


def command(args, *, cwd=None, stdin=None, allow_failure=False):
    # Do not print command input: Secrets are passed only via stdin, never argv.
    result = subprocess.run(args, cwd=cwd, input=stdin, text=True, capture_output=True)
    if result.returncode and not allow_failure:
        message = result.stderr.strip() or result.stdout.strip() or 'command failed'
        key = os.environ.get('OPENROUTER_API_KEY')
        if key:
            message = message.replace(key, '[REDACTED]')
        raise SystemExit(message)
    return result


def api(repo, endpoint, *, method='GET', payload=None, allow_failure=False):
    args = ['gh', 'api', f'repos/{repo}/{endpoint}', '--method', method]
    if payload is not None:
        args += ['--input', '-']
    return command(args, stdin=json.dumps(payload) if payload is not None else None, allow_failure=allow_failure)


def export_project(destination):
    destination = Path(destination)
    for name in DIRECTORIES:
        source = ROOT / name
        if source.is_dir():
            shutil.copytree(source, destination / name, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns('__pycache__', '.pytest_cache', '*.pyc', '.env', '.env.*'))
    for name in FILES:
        if (ROOT / name).is_file():
            shutil.copyfile(ROOT / name, destination / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True, help='OWNER/REPOSITORY')
    parser.add_argument('--create', action='store_true', help='Create a new repository if authorized.')
    parser.add_argument('--public', action='store_true', help='Explicitly consent to creating a PUBLIC repository.')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*', args.repo):
        parser.error('Invalid OWNER/REPOSITORY.')
    if args.create and not args.public:
        parser.error('A new public repository requires explicit --public consent.')
    if args.create:
        command(['gh', 'repo', 'create', args.repo, '--public', '--description', '觀局：每日全球大局情報'])
    repository = json.loads(command(['gh', 'api', f'repos/{args.repo}']).stdout)
    if repository.get('private'):
        raise SystemExit('GitHub Free Pages requires a public repository. No visibility change was made.')
    if repository.get('default_branch', 'main') != 'main' and repository.get('size', 0):
        raise SystemExit('This project uses main. Choose a new main-branch repository; existing history was preserved.')

    # Store credentials before pushing: the first push can immediately trigger Actions.
    for name in ('OPENROUTER_API_KEY', 'YOUTUBE_API_KEY', 'REDDIT_ACCESS_TOKEN'):
        value = os.environ.get(name)
        if value:
            command(['gh', 'secret', 'set', name, '--repo', args.repo], stdin=value)
    print('Repository verified; supplied API keys stored in repository Secrets.')

    with tempfile.TemporaryDirectory(prefix='macroeye-export-') as directory:
        work = Path(directory) / 'repo'
        command(['gh', 'repo', 'clone', args.repo, str(work)])
        user = json.loads(command(['gh', 'api', 'user']).stdout)
        command(['git', 'config', 'user.name', user['login']], cwd=work)
        command(['git', 'config', 'user.email', f"{user['id']}+{user['login']}@users.noreply.github.com"], cwd=work)
        command(['git', 'checkout', '-B', 'main'], cwd=work)
        export_project(work)
        command(['git', 'add', '.'], cwd=work)
        difference = command(['git', 'diff', '--cached', '--quiet'], cwd=work, allow_failure=True)
        if difference.returncode:
            command(['git', 'commit', '-m', 'feat: 部署獨立觀局情報系統'], cwd=work)
            # This command-local helper does not alter the user's global Git configuration.
            command(['git', '-c', 'credential.helper=!gh auth git-credential', 'push', 'origin', 'main'], cwd=work)
    api(args.repo, 'actions/permissions/workflow', method='PUT',
        payload={'default_workflow_permissions': 'write', 'can_approve_pull_request_reviews': False})
    page = api(args.repo, 'pages', allow_failure=True)
    if page.returncode == 0:
        api(args.repo, 'pages', method='PUT', payload={'build_type': 'workflow'})
    elif '404' in page.stderr or '404' in page.stdout:
        api(args.repo, 'pages', method='POST', payload={'build_type': 'workflow'})
    else:
        raise SystemExit('Unable to read Pages permissions; source upload succeeded, Pages remains unconfirmed.')
    command(['gh', 'workflow', 'run', 'daily.yml', '--repo', args.repo, '--ref', 'main'])
    print(f'https://github.com/{args.repo}/actions')
    print('Deployment was requested; check the completed deploy job before assuming the site is live.')


if __name__ == '__main__':
    main()
