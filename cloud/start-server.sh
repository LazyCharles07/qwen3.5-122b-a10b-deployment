#!/usr/bin/env bash
set -euo pipefail
umask 077
export PATH=/root/miniconda3/bin:/usr/local/cuda/bin:$PATH
export LD_LIBRARY_PATH=/usr/local/cuda/lib64:${LD_LIBRARY_PATH:-}

DEPLOY_ROOT=/root/autodl-tmp/qwen-deploy
# Optional overrides are local-only. Never commit this file if it contains secrets.
if [[ -f "$DEPLOY_ROOT/private/server.env" ]]; then
  source "$DEPLOY_ROOT/private/server.env"
fi
LLAMA_BIN=${LLAMA_BIN:-/root/autodl-tmp/llama.cpp/build-sm120/bin/llama-server}
MODEL=${MODEL:-/root/autodl-tmp/models/Qwen3.5-122B/UD-Q4_K_XL/Qwen3.5-122B-A10B-UD-Q4_K_XL-00001-of-00003.gguf}
MMPROJ=${MMPROJ:-/root/autodl-tmp/models/Qwen3.5-122B/mmproj-F16.gguf}
TOTAL_CONTEXT=${TOTAL_CONTEXT:-786432}
PARALLEL=${PARALLEL:-3}
UBATCH=${UBATCH:-128}
YARN_SCALE=${YARN_SCALE:-1}
for value in "$TOTAL_CONTEXT" "$PARALLEL" "$UBATCH" "$YARN_SCALE"; do
  [[ "$value" =~ ^[1-9][0-9]*$ ]] || { echo 'Invalid positive integer setting' >&2; exit 1; }
done
(( TOTAL_CONTEXT % PARALLEL == 0 )) || { echo 'Context must divide evenly into slots' >&2; exit 1; }
[[ -x "$LLAMA_BIN" && -f "$MODEL" && -f "$MMPROJ" && -s "$DEPLOY_ROOT/private/cloud-api-key" ]]
extra=()
if (( YARN_SCALE > 1 )); then
  extra+=(--rope-scaling yarn --rope-scale "$YARN_SCALE" --yarn-orig-ctx 262144)
fi
exec "$LLAMA_BIN" \
  --model "$MODEL" --mmproj "$MMPROJ" --alias qwen3.5-122b-a10b \
  --host 127.0.0.1 --port 6006 --api-key-file "$DEPLOY_ROOT/private/cloud-api-key" \
  --ctx-size "$TOTAL_CONTEXT" --parallel "$PARALLEL" --no-kv-unified \
  --threads 24 --threads-batch 24 --threads-http 8 \
  --n-gpu-layers 99 --n-cpu-moe 0 --fit off --flash-attn on \
  --cache-type-k bf16 --cache-type-v bf16 --batch-size 512 --ubatch-size "$UBATCH" \
  --cache-ram 0 --ctx-checkpoints 4 --jinja \
  --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0 \
  --presence-penalty 1.5 --repeat-penalty 1.0 \
  --n-predict 8192 --timeout 3600 --no-context-shift \
  --image-min-tokens 1024 --image-max-tokens 4096 --no-ui "${extra[@]}"
