"""Run a UTF-8 shell script over SSH; credentials stay in ssh.txt.

First connection pins the server key to ops/private/known_hosts.
Later connections reject changed keys. Never prints credentials.
"""
from pathlib import Path
import argparse
import base64
import hashlib
import re
import sys
import time
import logging
import paramiko
logging.getLogger('paramiko').setLevel(logging.CRITICAL)

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("script", type=Path)
parser.add_argument("--timeout", type=int, default=120)
parser.add_argument("--upload-key", action="store_true", help="Synchronize internal API key without printing it")
parser.add_argument("--put", nargs=2, action="append", default=[], metavar=('LOCAL','REMOTE'))
parser.add_argument("--get", nargs=2, action="append", default=[], metavar=('REMOTE','LOCAL'))
args = parser.parse_args()
lines = [line.strip() for line in (ROOT / "ssh.txt").read_text(encoding="utf-8-sig").splitlines() if line.strip()]
match = re.search(r"ssh\s+-p\s+(\d+)\s+([^\s@]+)@([^\s]+)", lines[0])
if not match or len(lines) < 2:
    raise SystemExit("ssh.txt must contain SSH command and password on the next line")
port, username, hostname = match.groups()
private = ROOT / "ops" / "private"
private.mkdir(parents=True, exist_ok=True)
hostkeys = private / "known_hosts"
client = paramiko.SSHClient()
if hostkeys.exists():
    client.load_host_keys(str(hostkeys))

class PinFirstKey(paramiko.MissingHostKeyPolicy):
    def missing_host_key(self, cli, name, key):
        digest = base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")
        expected_file = private / 'ssh-host-fingerprint.txt'
        expected = expected_file.read_text(encoding='utf-8-sig').strip() if expected_file.exists() else ''
        if expected != 'SHA256:' + digest:
            raise paramiko.SSHException('First-use host fingerprint is missing or mismatched; verify it in the trusted AutoDL console')
        print('First-use SSH fingerprint verified against the private trust file', flush=True)
        cli.get_host_keys().add(name, key.get_name(), key)
        cli.save_host_keys(str(hostkeys))

client.set_missing_host_key_policy(PinFirstKey())
try:
    for attempt in range(1, 4):
        try:
            client.connect(hostname, port=int(port), username=username, password=lines[1],
                           look_for_keys=False, allow_agent=False, timeout=15,
                           auth_timeout=15, banner_timeout=15)
            break
        except (paramiko.BadHostKeyException, paramiko.AuthenticationException):
            raise
        except (OSError, paramiko.SSHException) as exc:
            client.close()
            if attempt == 3: raise
            print(f'SSH connect retry {attempt}/3 ({type(exc).__name__})', flush=True)
            time.sleep(5)
    client.get_transport().set_keepalive(20)
    if args.put or args.get:
        with client.open_sftp() as transfer:
            for local, remote in args.put:
                transfer.put(local, remote)
                transfer.chmod(remote, 0o600)
                print('Uploaded '+Path(local).name, flush=True)
            for remote, local in args.get:
                target = Path(local).resolve()
                if not target.is_relative_to(ROOT):
                    raise ValueError('Download target must stay in this workspace')
                target.parent.mkdir(parents=True, exist_ok=True)
                transfer.get(remote, str(target))
                print('Downloaded '+target.name, flush=True)
    if args.upload_key:
        import json
        import errno
        cloud_key = json.loads((private / 'gateway-secrets.json').read_text(encoding='utf-8-sig'))['CLOUD_API_KEY']
        sftp = client.open_sftp()
        remote_dir = '/root/autodl-tmp/qwen-deploy/private'
        try:
            sftp.mkdir(remote_dir, mode=0o700)
        except OSError as exc:
            if exc.errno != errno.EEXIST:
                # Some SFTP servers omit EEXIST; verify directory instead.
                sftp.stat(remote_dir)
        sftp.chmod(remote_dir, 0o700)
        remote_key = remote_dir + '/cloud-api-key'
        try:
            with sftp.open(remote_key, 'r') as stream:
                existing = stream.read().decode().strip()
            if existing != cloud_key:
                raise RuntimeError('Existing cloud key differs; refusing to overwrite')
        except FileNotFoundError:
            with sftp.open(remote_key, 'wx') as stream:
                stream.write(cloud_key + '\n')
        sftp.chmod(remote_key, 0o600)
        sftp.close()
        print('Internal key synchronized (not displayed)', flush=True)
    stdin, stdout, stderr = client.exec_command("bash -s", timeout=args.timeout)
    stdin.write(args.script.read_text(encoding="utf-8-sig"))
    stdin.flush()
    stdin.channel.shutdown_write()
    # Commands are deliberately bounded; drain both streams to avoid deadlock.
    import time
    channel = stdout.channel
    deadline = time.monotonic() + args.timeout
    while True:
        if channel.recv_ready():
            sys.stdout.buffer.write(channel.recv(65536)); sys.stdout.buffer.flush()
        if channel.recv_stderr_ready():
            sys.stderr.buffer.write(channel.recv_stderr(65536)); sys.stderr.buffer.flush()
        if channel.exit_status_ready() and not channel.recv_ready() and not channel.recv_stderr_ready():
            break
        if time.monotonic() > deadline:
            raise TimeoutError("Remote command timed out; a detached process may still be running")
        time.sleep(0.05)
    sys.exit(channel.recv_exit_status())
finally:
    client.close()
