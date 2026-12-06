"""Render a private Caddy key map with fixed identities for safe rate buckets."""
from pathlib import Path
import json,re

def render(root):
    root=Path(root)
    data=json.loads((root/'ops/private/gateway-secrets.json').read_text(encoding='utf-8-sig'))
    names=['FRIEND_API_KEY']+sorted([n for n in data if re.fullmatch(r'FRIEND_API_KEY_[0-9]+',n)],
                                  key=lambda n:int(n.rsplit('_',1)[1]))
    keys=[]
    for name in names:
        value=data[name]
        if not re.fullmatch(r'sk-friend-[a-f0-9]{64}',value):raise ValueError('Invalid friend key '+name)
        keys.append(value)
    if len(keys)!=len(set(keys)) or data['CLOUD_API_KEY'] in keys:raise ValueError('Keys must be distinct')
    lines=['map {http.request.header.Authorization} {friend_id} {']
    lines += ['    "Bearer '+key+'" friend'+str(i) for i,key in enumerate(keys,1)]
    lines += ['    default denied','}','@bad_key expression `{friend_id} == "denied"`']
    target=root/'ops/private/friend-auth.caddy'
    target.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return len(keys)

if __name__=='__main__':
    print('Rendered private authentication map for',render(Path(__file__).resolve().parents[1]),'keys; values not displayed')
