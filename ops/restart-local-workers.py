"""Restart only this project's tunnel and Caddy; the supervisor restores them."""
from pathlib import Path
import os
import time
import psutil

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'ops/private'
roles=[('tunnel.pid',str(ROOT/'ops/tunnel.py')),('caddy.pid',str(ROOT/'Caddyfile'))]
old={}
for filename,required in roles:
    pid=int((PRIVATE/filename).read_text().strip())
    process=psutil.Process(pid)
    if required not in process.cmdline():
        raise RuntimeError('Refusing to stop an unrelated process')
    old[filename]=pid
    process.terminate()
    print('Stopped managed worker',filename,pid,flush=True)
deadline=time.monotonic()+30
while time.monotonic()<deadline:
    ready=True
    for filename,required in roles:
        try:
            pid=int((PRIVATE/filename).read_text().strip())
            process=psutil.Process(pid)
            if pid==old[filename] or required not in process.cmdline(): ready=False
        except (OSError,ValueError,psutil.Error):
            ready=False
    if ready: break
    time.sleep(1)
else:
    raise RuntimeError('Supervisor did not restore both workers within 30 seconds')
print('Workers restored by console-free supervisor:',
      {name:int((PRIVATE/name).read_text().strip()) for name,_ in roles},flush=True)
