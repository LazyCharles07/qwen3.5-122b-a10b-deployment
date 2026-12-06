"""Rotate one public key, preserve the cloud key, and back up before writing."""
from pathlib import Path
from datetime import datetime
import argparse
import json
import secrets
import shutil
from gateway_auth import render

ROOT = Path(__file__).resolve().parents[1]


def rotate(root, slot):
    private = root / 'ops/private'
    file = private / 'gateway-secrets.json'
    data = json.loads(file.read_text(encoding='utf-8-sig'))
    field = 'FRIEND_API_KEY' if slot == 1 else f'FRIEND_API_KEY_{slot}'
    old = data[field]
    updates = [(p, p.read_text(encoding='utf-8-sig')) for p in private.glob('friend*access.txt')]
    updates = [(p, text) for p, text in updates if old in text]
    if not any(p.name == f'friend-{slot}-access.txt' for p, _ in updates):
        raise ValueError('The individual access file is missing or stale; no keys were changed')
    backup = private / ('key-backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir()
    shutil.copy2(file, backup / file.name)
    for p, _ in updates:
        shutil.copy2(p, backup / p.name)
    new = 'sk-friend-' + secrets.token_hex(32)
    data[field] = new
    file.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    for p, text in updates:
        p.write_text(text.replace(old, new), encoding='utf-8')
    render(root)
    return backup


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--slot', type=int, choices=[1, 2, 3], required=True)
    args = parser.parse_args()
    print('Key rotated; backup:', rotate(ROOT, args.slot))
    print('Restart the local workers to apply it. Copy the new key from its private access file.')
