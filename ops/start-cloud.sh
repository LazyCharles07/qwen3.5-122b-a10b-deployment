#!/usr/bin/env bash
set -euo pipefail
export PATH=/root/miniconda3/bin:/usr/local/cuda/bin:$PATH
cd /root/autodl-tmp/qwen-deploy
mkdir -p logs
exec 9>start.lock
flock -n 9 || { echo 'Another startup operation is in progress' >&2; exit 1; }
state=$(python - <<'PY'
from pathlib import Path
import socket
root=Path('/root/autodl-tmp/qwen-deploy')
pidfile=root/'server.pid'
running=False
if pidfile.exists():
    try:
        pid=int(pidfile.read_text().strip())
        proc=Path('/proc')/str(pid)
        args=(proc/'cmdline').read_bytes().decode().split('\0')
        executable=str((proc/'exe').readlink()).removesuffix(' (deleted)')
        def value(flag):
            return args[args.index(flag)+1] if flag in args else None
        running=(executable.endswith('/llama-server') and value('--host')=='127.0.0.1'
                 and value('--port')=='6006' and value('--alias')=='qwen3.5-122b-a10b')
    except (OSError,ValueError,IndexError):
        pass
if running:
    print('RUNNING')
else:
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',6006))
    print('START')
PY
)
if [[ "$state" == RUNNING ]]; then
  echo 'Existing managed model process retained; readiness will be checked separately.'
  exit 0
fi
test -f start-server.sh
nohup bash ./start-server.sh >> logs/server.log 2>&1 < /dev/null 9>&- &
echo $! > server.pid
echo 'Model started in background; run the readiness check before publishing.'
