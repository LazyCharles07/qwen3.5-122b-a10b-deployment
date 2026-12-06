"""Console-free Windows supervisor, launched by Task Scheduler via pythonw.

Children use CREATE_NO_WINDOW and log to files. API keys stay in the Caddy
environment; no credentials are passed as command-line arguments.
"""
from pathlib import Path
from ctypes import wintypes
import ctypes
import json
import logging
import os
import re
import subprocess
import sys
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / 'ops/private'
LOGS = ROOT / 'ops/logs'
PYTHON = Path(sys.executable).with_name('python.exe')
CADDY = ROOT / 'bin/caddy-ratelimit.exe'
TUNNEL = ROOT / 'ops/tunnel.py'
LOGS.mkdir(exist_ok=True)
logging.basicConfig(filename=LOGS/'supervisor.log', encoding='utf-8', level=logging.INFO,
                    format='%(asctime)s %(levelname)s %(message)s')
LOG = logging.getLogger('qwen-supervisor')

def identity(path):
    return os.path.normcase(str(Path(path).resolve()))

def matching_process(pid, executable, required_arg):
    try:
        p = psutil.Process(pid)
        if p.is_running() and identity(p.exe()) == identity(executable) and required_arg in p.cmdline():
            return p
    except (psutil.Error, OSError):
        pass
    return None

def find_process(pid_file, executable, required_arg):
    if pid_file.exists():
        try:
            p=matching_process(int(pid_file.read_text().strip()), executable, required_arg)
            if p: return p
        except (ValueError,OSError):
            pass
    for p in psutil.process_iter(['pid','name']):
        if (p.info['name'] or '').lower() != executable.name.lower(): continue
        found=matching_process(p.pid, executable, required_arg)
        if found:
            pid_file.write_text(str(found.pid),encoding='ascii')
            return found
    return None

def caddy_env():
    from gateway_auth import render
    render(ROOT)
    keys=json.loads((PRIVATE/'gateway-secrets.json').read_text(encoding='utf-8-sig'))
    for name in ('CLOUD_API_KEY','CLIENT_API_KEY'):
        if not re.fullmatch(r'sk-(cloud|client)-[a-f0-9]{64}', keys.get(name,'')):
            raise ValueError('Missing or invalid '+name)
    if keys['CLOUD_API_KEY']==keys['CLIENT_API_KEY']:
        raise ValueError('Internal and public API keys must differ')
    host=(ROOT/'ops/funnel-host.txt').read_text(encoding='utf-8-sig').strip()
    if not re.fullmatch(r'[a-zA-Z0-9.-]+',host): raise ValueError('Invalid Funnel host')
    env=os.environ.copy()
    env.update({name:keys[name] for name in ('CLOUD_API_KEY','CLIENT_API_KEY')})
    env['CADDY_STORAGE_ROOT']=(PRIVATE/'caddy-data').as_posix()
    env['FUNNEL_HOST']=host
    limits=ROOT/'ops/gateway-profile.json'
    rpm=json.loads(limits.read_text()).get('requests_per_minute',6) if limits.exists() else 6
    if type(rpm) is not int or not 1<=rpm<=120: raise ValueError('Invalid authenticated request rate')
    env['CLIENT_REQUESTS_PER_MINUTE']=str(rpm)
    return env

def launch(role,args,pid_file,env=None):
    stamp=time.strftime('%Y%m%d-%H%M%S')+'-'+str(time.time_ns()%1_000_000_000)
    with (LOGS/f'{role}-{stamp}.log').open('ab',buffering=0) as output:
        if role=='gateway':
            check=subprocess.run([str(CADDY),'validate','--config',str(ROOT/'Caddyfile'),'--adapter','caddyfile'],
                cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,timeout=30)
            if check.returncode:
                raise RuntimeError('Caddy validation failed; see gateway log')
        p=subprocess.Popen(args,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,
            stdout=output,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    pid_file.write_text(str(p.pid),encoding='ascii')
    LOG.info('%s started, pid=%s, CREATE_NO_WINDOW',role,p.pid)
    return p

def main():
    kernel32=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel32.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype=wintypes.HANDLE
    kernel32.ReleaseMutex.argtypes=[wintypes.HANDLE]
    kernel32.CloseHandle.argtypes=[wintypes.HANDLE]
    mutex=kernel32.CreateMutexW(None,True,'Local\\QwenLocalGatewaySupervisor')
    if not mutex: raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error()==183:
        kernel32.CloseHandle(mutex)
        return
    try:
        (PRIVATE/'supervisor.pid').write_text(str(os.getpid()),encoding='ascii')
        LOG.info('Console-free supervisor started, pid=%s',os.getpid())
        while True:
            try:
                if not find_process(PRIVATE/'tunnel.pid',PYTHON,str(TUNNEL)):
                    launch('tunnel',[str(PYTHON),'-u',str(TUNNEL)],PRIVATE/'tunnel.pid')
                if not find_process(PRIVATE/'caddy.pid',CADDY,str(ROOT/'Caddyfile')):
                    launch('gateway',[str(CADDY),'run','--config',str(ROOT/'Caddyfile'),'--adapter','caddyfile'],
                           PRIVATE/'caddy.pid',caddy_env())
            except Exception:
                LOG.exception('Managed process check failed; retrying in 5 seconds')
            time.sleep(5)
    finally:
        kernel32.ReleaseMutex(mutex)
        kernel32.CloseHandle(mutex)

if __name__=='__main__':
    try:
        main()
    except Exception:
        LOG.exception('Supervisor stopped unexpectedly')
        sys.exit(1)
