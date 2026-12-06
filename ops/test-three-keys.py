"""Check key separation and real API calls, without printing credentials."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import argparse,collections,json,ssl,threading,urllib.request,urllib.error
ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser();parser.add_argument('--public-only',action='store_true');args=parser.parse_args()
keys=json.loads((ROOT/'ops/private/gateway-secrets.json').read_text())
ctx=ssl.create_default_context() if args.public_only else ssl.create_default_context(cafile=str(ROOT/'ops/private/caddy-data/pki/authorities/local/root.crt'))
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ctx))
base='https://'+(ROOT/'ops/funnel-host.txt').read_text().strip() if args.public_only else 'https://127.0.0.1:8443'
def call(key=None,path='/v1/models',body=None):
 headers={}
 if key:headers['Authorization']='Bearer '+key
 data=None
 if body is not None:data=json.dumps(body).encode();headers['Content-Type']='application/json'
 req=urllib.request.Request(base+path,data=data,headers=headers)
 try:
  with opener.open(req,timeout=120) as r:return r.status,r.read().decode()
 except urllib.error.HTTPError as e:return e.code,e.read().decode()
results={}
if not args.public_only:
 for name,key in [('missing',None),('wrong','sk-invalid'),('internal_rejected',keys['CLOUD_API_KEY'])]:
  status,_=call(key);results[name]=status;assert status==401,(name,status)
names=['CLIENT_API_KEY','CLIENT_API_KEY_2','CLIENT_API_KEY_3']
if not args.public_only:
 for i,name in enumerate(names,1):
  status,_=call(keys[name]);results['client'+str(i)+'_models']=status;assert status==200,status
barrier=threading.Barrier(3)
def run(i):
 barrier.wait()
 status,raw=call(keys[names[i]],'/v1/chat/completions',{'model':'qwen3.5-122b-a10b','messages':[{'role':'user','content':f'Return only the number: {40+i} + 2 = ?'}],
    'max_tokens':32,'temperature':0.0,'presence_penalty':0.0,'chat_template_kwargs':{'enable_thinking':False}})
 assert status==200,(status,raw[:200])
 answer=json.loads(raw)['choices'][0]['message']['content'];assert str(42+i) in answer,answer
 return {'client':i+1,'status':status,'answer':answer}
with ThreadPoolExecutor(max_workers=3) as pool:results['concurrent']=list(pool.map(run,range(3)))
# Three calls per key have not been used: one models call + one chat so far.
if not args.public_only:
 statuses=[call(keys[names[0]])[0] for _ in range(5)]
 results['client1_remaining_burst']=statuses
 assert 429 in statuses,statuses
 status,_=call(keys[names[1]]);results['client2_independent']=status;assert status==200,status
print(json.dumps(results,ensure_ascii=False,indent=2))
name='test-three-public.json' if args.public_only else 'test-three-keys.json'
(ROOT/'ops/logs'/name).write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
