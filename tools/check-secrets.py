"""Scan Git content without ever printing matched secret values."""
from pathlib import Path, PurePosixPath
import argparse
import json
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
RULES = {
    'api-token': re.compile(rb'\b(?:sk-(?:cloud|friend)-[a-f0-9]{64}|sk-(?:proj-|ant-)?[A-Za-z0-9_-]{32,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b'),
    'private-key': re.compile(rb'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----'),
    'personal-user-path': re.compile(rb'[A-Za-z]:[\\/](?:Users|Documents and Settings)[\\/][^\s\"\']+'),
    'cloud-ssh-host': re.compile(rb'connect\.[a-z0-9.-]+\.seetacloud\.com', re.I),
}
FUNNEL = re.compile(rb'https?://([a-z0-9.-]+\.ts\.net)', re.I)
ALLOWED_HOSTS = {b'your-device.your-tailnet.ts.net'}


def forbidden_path(name):
    path = PurePosixPath(name.lower())
    if path.name.endswith('.example'):
        return False
    return (any(part in ('private', 'logs', 'caddy-data', 'bin', 'models', '.venv') for part in path.parts)
            or path.name in ('ssh.txt', 'gateway-secrets.json', 'friend-auth.caddy', 'funnel-host.txt', 'gateway-profile.json')
            or path.name.startswith(('known_hosts', 'id_rsa', 'id_ed25519'))
            or (path.name.startswith('friend') and path.name.endswith('access.txt'))
            or path.name == '.env' or path.name.startswith('.env.')
            or re.search(r'\.sqlite(?:3)?(?:-wal|-shm)?$', path.name) is not None
            or path.suffix in ('.pem', '.key', '.p12', '.pfx', '.gguf', '.exe', '.dll', '.so', '.log', '.jsonl', '.db', '.pid'))


def scan_blob(name, data):
    findings = []
    if forbidden_path(name):
        findings.append({'path': name, 'rule': 'forbidden-file', 'line': 0})
    for rule, pattern in RULES.items():
        for match in pattern.finditer(data):
            findings.append({'path': name, 'rule': rule, 'line': data.count(b'\n', 0, match.start()) + 1})
    for match in FUNNEL.finditer(data):
        if match.group(1).lower() not in ALLOWED_HOSTS:
            findings.append({'path': name, 'rule': 'real-funnel-host', 'line': data.count(b'\n', 0, match.start()) + 1})
    return findings


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args])


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--staged', action='store_true')
    group.add_argument('--history', action='store_true')
    args = parser.parse_args()
    findings = []
    checked = 0
    if args.history:
        objects = git('rev-list', '--objects', '--all').decode().splitlines()
        for item in objects:
            oid, _, name = item.partition(' ')
            if not name or git('cat-file', '-t', oid).strip() != b'blob':
                continue
            checked += 1
            findings.extend(scan_blob(name, git('cat-file', 'blob', oid)))
    else:
        names = (git('diff', '--cached', '--name-only', '--diff-filter=ACMR', '-z') if args.staged
                 else git('ls-files', '-z'))
        for raw_name in names.split(b'\0'):
            if not raw_name:
                continue
            name = raw_name.decode('utf-8')
            checked += 1
            data = git('show', ':' + name) if args.staged else (ROOT / name).read_bytes()
            findings.extend(scan_blob(name, data))
    print(json.dumps({'checked_files_or_blobs': checked, 'findings': findings}, ensure_ascii=False, indent=2))
    if not checked:
        print('No files were checked; stage files or create the intended commit first.', file=sys.stderr)
        return 2
    return 1 if findings else 0


if __name__ == '__main__':
    sys.exit(main())
