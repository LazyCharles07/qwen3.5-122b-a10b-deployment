"""Generate local credentials and examples without printing secret values."""
from pathlib import Path
import argparse
import json
import os
import re
import secrets
from gateway_auth import render

ROOT = Path(__file__).resolve().parents[1]


def write_access(root, data, host):
    private = root / 'ops/private'
    for i, name in enumerate(('CLIENT_API_KEY', 'CLIENT_API_KEY_2', 'CLIENT_API_KEY_3'), 1):
        text = (f'Base URL: https://{host}/v1\nAPI Key: {data[name]}\n'
                'Model: qwen3.5-122b-a10b\n')
        (private / f'client-{i}-access.txt').write_text(text, encoding='utf-8')


def initialize(root, host):
    if not re.fullmatch(r'[a-z0-9-]+\.[a-z0-9-]+\.ts\.net', host):
        raise ValueError('Use the hostname from your own Tailscale status, without https:// or a path')
    if host.startswith('your-device.'):
        raise ValueError('Replace the example hostname with your own device hostname')
    os.umask(0o077)
    private = root / 'ops/private'
    private.mkdir(parents=True, exist_ok=True)
    (root / 'ops/logs').mkdir(exist_ok=True)
    hostfile = root / 'ops/funnel-host.txt'
    if hostfile.exists() and hostfile.read_text(encoding='utf-8-sig').strip() != host:
        raise ValueError('Existing host differs; back up and review it before changing the deployment URL')
    target = private / 'gateway-secrets.json'
    data = json.loads(target.read_text(encoding='utf-8-sig')) if target.exists() else {}
    if any(name != 'CLOUD_API_KEY' and not re.fullmatch(r'CLIENT_API_KEY(?:_[0-9]+)?', name) for name in data):
        raise ValueError('Existing credential fields differ; back up and review the namespace before migration')
    data.setdefault('CLOUD_API_KEY', 'sk-cloud-' + secrets.token_hex(32))
    for name in ('CLIENT_API_KEY', 'CLIENT_API_KEY_2', 'CLIENT_API_KEY_3'):
        data.setdefault(name, 'sk-client-' + secrets.token_hex(32))
    for name, value in data.items():
        if name == 'CLOUD_API_KEY' or re.fullmatch(r'CLIENT_API_KEY(?:_[0-9]+)?', name):
            prefix = 'cloud' if name == 'CLOUD_API_KEY' else 'client'
            if not re.fullmatch('sk-' + prefix + '-[a-f0-9]{64}', value):
                raise ValueError('Invalid key format in ' + name)
    values = [value for name, value in data.items() if name == 'CLOUD_API_KEY' or name.startswith('CLIENT_API_KEY')]
    if len(values) != len(set(values)):
        raise ValueError('All keys must be distinct')
    target.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    hostfile.write_text(host + '\n', encoding='utf-8')
    profile = root / 'ops/gateway-profile.json'
    if not profile.exists():
        profile.write_text(json.dumps({'model_profile': 'triple-256k', 'parallel': 3,
                                      'requests_per_minute': 18}, indent=2), encoding='utf-8')
    write_access(root, data, host)
    render(root)
    return private


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', required=True)
    args = parser.parse_args()
    print('Private credentials initialized/preserved at', initialize(ROOT, args.host))
    print('Keys were not printed. Share only each individual client access file.')
