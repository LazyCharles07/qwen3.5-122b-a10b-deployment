set -euo pipefail
export PATH=/root/miniconda3/bin:/usr/local/cuda/bin:$PATH
python - <<'PY'
import json,time,urllib.request
from pathlib import Path
key=Path('/root/autodl-tmp/qwen-deploy/private/cloud-api-key').read_text().strip()
for attempt in range(90):
    try:
        req=urllib.request.Request('http://127.0.0.1:6006/slots',headers={'Authorization':'Bearer '+key})
        with urllib.request.urlopen(req,timeout=3) as r:s=json.load(r)
        print(json.dumps({'cloud_ready':True,'slots':[{'id':x['id'],'n_ctx':x['n_ctx']} for x in s]}));break
    except Exception:
        if attempt==89:raise
        time.sleep(2)
PY
