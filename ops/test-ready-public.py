"""Final public vision and thinking streams, after the three-key tests."""
from pathlib import Path
import base64,io,json,ssl,time,urllib.request
from PIL import Image
ROOT=Path(__file__).resolve().parents[1]
host=(ROOT/'ops/funnel-host.txt').read_text().strip()
key=json.loads((ROOT/'ops/private/gateway-secrets.json').read_text())['FRIEND_API_KEY_3']
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
def request(body):
 return urllib.request.Request('https://'+host+'/v1/chat/completions',data=json.dumps(body).encode(),
    headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
png=io.BytesIO();Image.new('RGB',(1024,1024),(255,0,0)).save(png,format='PNG')
body={'model':'qwen3.5-122b-a10b','messages':[{'role':'user','content':[{'type':'text','text':'What is the main color? Give one color word.'},
  {'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(png.getvalue()).decode()}}]}],
  'max_tokens':32,'presence_penalty':0.0,'chat_template_kwargs':{'enable_thinking':False}}
with opener.open(request(body),timeout=180) as response:
 vision=json.load(response)['choices'][0]['message']['content']
assert 'red' in vision.lower() or '红' in vision,vision
results={'vision':{'status':200,'answer':vision}}
body={'model':'qwen3.5-122b-a10b','messages':[{'role':'user','content':'Compute 37 times 48. Give only the integer as the final answer.'}],
      'max_tokens':8192,'temperature':0.6,'presence_penalty':1.5,'seed':42,'stream':True,
      'stream_options':{'include_usage':True},'chat_template_kwargs':{'enable_thinking':True}}
start=time.monotonic();reasoning='';answer='';first_reason=None;first_answer=None;done=False
with opener.open(request(body),timeout=180) as response:
 assert response.status==200
 for line in response:
  if not line.startswith(b'data: '):continue
  data=line[6:].strip()
  if data==b'[DONE]':done=True;break
  item=json.loads(data)
  for choice in item.get('choices',[]):
   delta=choice.get('delta',{});r=delta.get('reasoning_content') or '';a=delta.get('content') or ''
   if r and first_reason is None:first_reason=round(time.monotonic()-start,3)
   if a and first_answer is None:first_answer=round(time.monotonic()-start,3)
   reasoning+=r;answer+=a
assert done and '1776' in answer,(done,answer)
results['thinking_stream']={'status':200,'done':done,'first_reasoning_seconds':first_reason,
    'first_answer_seconds':first_answer,'reasoning_characters':len(reasoning),'answer':answer}
print(json.dumps(results,ensure_ascii=False,indent=2))
(ROOT/'ops/logs/test-ready-public.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
