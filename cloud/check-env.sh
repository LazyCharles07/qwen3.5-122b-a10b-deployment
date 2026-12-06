#!/usr/bin/env bash
set -euo pipefail
test -x /root/autodl-tmp/llama.cpp/build-sm120/bin/llama-server
test -s /root/autodl-tmp/qwen-deploy/private/cloud-api-key
test -f /root/autodl-tmp/qwen-deploy/start-server.sh
nvidia-smi --query-gpu=name,memory.total --format=csv
echo 'Cloud executable, launcher and private key file are present; key not displayed.'
