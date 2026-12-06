"""Verify gateway Responses support, SSE, tool calls and the existing boundaries."""
from pathlib import Path
import argparse,json,ssl,time,urllib.request,urllib.error
ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser();parser.add_argument('--public',action='store_true');args=parser.parse_args()
keys=json.loads((ROOT/'ops/private/gateway-secrets.json').read_text())
host=(ROOT/'ops/funnel-host.txt').read_text().strip()
base='https://'+host if args.public else 'https://127.0.0.1:8443'
ctx=ssl.create_default_context() if args.public else ssl.create_default_context(cafile=str(ROOT/'ops/private/caddy-data/pki/authorities/local/root.crt'))
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ctx))
def request(path,body,key):
 headers={'Content-Type':'application/json'}
 if key:headers['Authorization']='Bearer '+key
 return urllib.request.Request(base+path,data=json.dumps(body).encode(),headers=headers)
def call(path,body,key):
 try:
  with opener.open(request(path,body,key),timeout=120) as response:return response.status,json.load(response)
 except urllib.error.HTTPError as e:return e.code,e.read().decode()[:400]
extra={'chat_template_kwargs':{'enable_thinking':False},'temperature':0.0,'presence_penalty':0.0}
simple={'model':'qwen3.5-122b-a10b','input':'Return only the number 42.','max_output_tokens':64,'extra_params':extra}
results={}
def save():
 name='test-responses-public.json' if args.public else 'test-responses-local.json'
 (ROOT/'ops/logs'/name).write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
for name,key in [('missing',None),('wrong','sk-invalid'),('internal',keys['CLOUD_API_KEY'])]:
 status,_=call('/v1/responses',simple,key);results[name]=status;assert status==401,(name,status)
key=keys['CLIENT_API_KEY_2']
status,data=call('/v1/responses',simple,key)
assert status==200,(status,data)
answer=''.join(c.get('text','') for o in data.get('output',[]) for c in o.get('content',[]) if c.get('type')=='output_text')
assert '42' in answer,answer
results['responses']={'status':status,'answer':answer}
save()
status,count=call('/v1/responses/input_tokens',{'model':'qwen3.5-122b-a10b','input':'Hello'},key)
assert status==200,(status,count)
results['input_tokens']={'status':status,'result':count}
save()
stream=dict(simple,stream=True)
events=[];text='';completed=False
with opener.open(request('/v1/responses',stream,key),timeout=120) as response:
 for line in response:
  if not line.startswith(b'data: '):continue
  raw=line[6:].strip()
  if raw==b'[DONE]':break
  item=json.loads(raw);kind=item.get('type')
  if kind and kind not in events:events.append(kind)
  if kind=='response.output_text.delta':text+=item.get('delta','')
  if kind=='response.completed':completed=True
assert completed and '42' in text,(events,text)
results['stream']={'completed':completed,'answer':text,'events':events}
save()
tool={'type':'function','name':'add_numbers','description':'Return the sum of two integers.',
      'parameters':{'type':'object','properties':{'a':{'type':'integer'},'b':{'type':'integer'}},'required':['a','b'],'additionalProperties':False}}
message={'role':'user','content':[{'type':'input_text','text':'Use add_numbers to add 17 and 25.'}]}
body={'model':'qwen3.5-122b-a10b','input':[message],'tools':[tool],
      'tool_choice':{'type':'function','name':'add_numbers'},'max_output_tokens':256,'extra_params':extra}
body['stream']=True
data=None;function_events=[]
with opener.open(request('/v1/responses',body,key),timeout=120) as response:
 status=response.status
 for line in response:
  if not line.startswith(b'data: '):continue
  raw=line[6:].strip()
  if raw==b'[DONE]':break
  item=json.loads(raw)
  if item.get('type') not in function_events:function_events.append(item.get('type'))
  if item.get('type')=='response.completed':data=item['response']
assert status==200 and data,(status,data)
calls=[o for o in data.get('output',[]) if o.get('type')=='function_call']
assert calls,calls
arguments=json.loads(calls[0]['arguments'])
assert arguments.get('a')==17 and arguments.get('b')==25,arguments
results['function_call']={'status':status,'name':calls[0]['name'],'arguments':arguments,'stream_events':function_events}
save()
replay={'model':'qwen3.5-122b-a10b','input':[message]+data['output']+[
    {'type':'function_call_output','call_id':calls[0]['call_id'],'output':'42'}],
    'tools':[tool],'tool_choice':'none','max_output_tokens':64,'extra_params':extra}
status,data=call('/v1/responses',replay,key)
assert status==200,(status,data)
answer=''.join(c.get('text','') for o in data.get('output',[]) for c in o.get('content',[]) if c.get('type')=='output_text')
assert '42' in answer,answer
results['function_output_replay']={'status':status,'answer':answer}
save()
# Authenticated management paths are still rejected by the gateway.
status,_=call('/props',{},keys['CLIENT_API_KEY_3']);results['management_path']=status;assert status==404,status
print(json.dumps(results,ensure_ascii=False,indent=2))
name='test-responses-public.json' if args.public else 'test-responses-local.json'
(ROOT/'ops/logs'/name).write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
