"""Force curl through the public Funnel relay, not its tailnet address."""
from pathlib import Path
import collections
import argparse
import json
import ipaddress
import subprocess
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
host = (ROOT/'ops/funnel-host.txt').read_text().strip()
parser=argparse.ArgumentParser()
parser.add_argument('--key-slot',type=int,choices=[1,2,3],default=1)
arguments=parser.parse_args()
key_name='CLIENT_API_KEY' if arguments.key_slot==1 else 'CLIENT_API_KEY_'+str(arguments.key_slot)
key = json.loads((ROOT/'ops/private/gateway-secrets.json').read_text())[key_name]
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
addresses=[]
for service in ['https://dns.google/resolve?name=','https://cloudflare-dns.com/dns-query?name=']:
    try:
        req=urllib.request.Request(service+host+'&type=A',headers={'Accept':'application/dns-json'})
        with opener.open(req,timeout=6) as r: dns=json.load(r)
        addresses=[a['data'] for a in dns.get('Answer',[]) if a['type']==1 and ipaddress.ip_address(a['data']).is_global]
        if addresses: break
    except Exception:
        pass
if not addresses:
    previous=ROOT/'ops/logs/test-public.json'
    if previous.exists():
        cached=json.loads(previous.read_text(encoding='utf-8'))['relay']
        if ipaddress.ip_address(cached).is_global:
            addresses=[cached]
            print('Public DNS-over-HTTPS unavailable; testing last verified public relay',flush=True)
if not addresses: raise SystemExit('Public A record not available; DNS/network check required')
address=addresses[0]
print('Public Funnel relay:',address,flush=True)

def request(path, auth=False, payload=None, force_public_relay=True):
    # A curl config over stdin keeps the key out of command-line listings.
    config='silent\nshow-error\nnoproxy = "*"\nconnect-timeout = 10\nmax-time = 60\n'
    config+='url = '+json.dumps('https://'+host+path)+'\n'
    if force_public_relay:
        config+='resolve = '+json.dumps(host+':443:'+address)+'\n'
    config+='write-out = "\\n%{http_code}"\n'
    if auth: config+='header = '+json.dumps('Authorization: Bearer '+key)+'\n'
    if payload is not None:
        config+='header = "Content-Type: application/json"\n'
        config+='data = '+json.dumps(json.dumps(payload))+'\n'
    result=subprocess.run(['curl.exe','--config','-'],input=config,encoding='utf-8',capture_output=True)
    if result.returncode: raise RuntimeError(result.stderr)
    raw,status=result.stdout.rsplit('\n',1)
    return int(status),raw

results={'relay':address}
status,_=request('/v1/models',force_public_relay=False)
results['normal_url_no_key']=status
print('normal_url_no_key:',status,flush=True)
assert status==401,status
status,_=request('/v1/models')
results['no_key']=status
print('no_key:',status,flush=True)
assert status==401,status
status,raw=request('/v1/models',True)
results['with_key']=status
print('with_key:',status,flush=True)
assert status==200,(status,raw[:200])
payload={'model':'qwen3.5-122b-a10b','messages':[{'role':'user','content':'只回答数字：8乘7等于多少？'}],
         'max_tokens':32,'chat_template_kwargs':{'enable_thinking':False}}
status,raw=request('/v1/chat/completions',True,payload)
results['chat']=status
assert status==200,(status,raw[:200])
results['answer']=json.loads(raw)['choices'][0]['message']['content']
assert '56' in results['answer'],results['answer']
print(json.dumps(results,ensure_ascii=False,indent=2))
(ROOT/'ops/logs/test-public.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
