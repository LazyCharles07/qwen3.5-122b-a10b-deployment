# Qwen3.5-122B-A10B：AutoDL 单卡部署与本地安全网关

虽然按本文的常开单卡、低并发方式部署，费用通常高于直接调用官方 API，但阿里云百炼已将 `qwen3.5-122b-a10b` 列入 **2027 年 3 月 1 日**的下线计划（以实际变更时间为准）。因此，我整理了这份经过实际部署与测试的教程，提供一种在该 API 下线后仍可自行运行这一模型的可行方式。[官方下线计划](https://help.aliyun.com/zh/model-studio/model-depreciation)

本教程在 AutoDL 的单张 RTX PRO 6000 96GB 上运行 GGUF 模型，由本地 Windows 网关建立 SSH 隧道、执行 API 鉴权和限流，再通过 Tailscale Funnel 提供公网 HTTPS。客户端只需要 Base URL 和 API Key，无需安装额外的网络软件。

默认配置是 **3 路并发、每路 262,144 tokens、BF16 K/V、视觉输入**。这来自一次指定硬件上的部署记录，不是所有驱动、量化版本和工作负载下的容量保证。1M 未完成验证，不作为本教程的推荐配置。

> 云端模型始终监听回环地址。网络隔离不代替平台服务条款；部署前自行确认账号和实例的使用规则。本仓库不分发模型权重、实际密钥、个人域名或原始请求日志。

## 目录与阅读顺序

| 文件 | 用途 |
| --- | --- |
| 本 README | 从环境准备到公网 API 的完整部署流程 |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | 启动、暂停、彻底停止、换 Key、切换网络 |
| [docs/API.md](docs/API.md) | 通用客户端参数、图片和思考流、Responses 边界 |
| [docs/CAPACITY.md](docs/CAPACITY.md) | 上下文、并发、显存和测试限制 |
| [docs/SECURITY.md](docs/SECURITY.md) | 凭据位置、忽略规则、发布前扫描 |
| [docs/VALIDATION.md](docs/VALIDATION.md) | 公开版检查结果与尚未重装验收的范围 |
| cloud/ | 云端启动脚本及参数模板 |
| ops/ | 本地 SSH、Caddy 守护与验证脚本 |
| Caddyfile | 回环监听、鉴权、限流和接口白名单 |
| ssh.txt.example | SSH 配置样例，使用前复制为被忽略的 ssh.txt |

所有 `YOUR_AUTODL_HOST`、示例设备名和路径均需按自己的环境替换。不要将教程目录与另一套正在运行的网关并行启动：两套会争用同一计划任务名称和回环端口。

本版计划任务统一命名为 `QwenLocalGateway`。已有部署更新前，先用原版本的停止入口停用本地后台，再更新并重新安装计划任务，避免遗留任务与新配置并行运行。

公开版统一使用 `CLIENT_API_KEY` 系列字段管理调用方凭据。旧版配置应先备份并核对字段和认证映射，再迁移到新命名；不要直接覆盖已有密钥文件。

## 0. 架构与前提

```mermaid
flowchart LR
    Client[OpenAI 兼容客户端] -->|公网 HTTPS 443| Funnel[Tailscale Funnel]
    Funnel -->|本机 HTTPS 8443| Caddy[Caddy 鉴权与限流]
    Caddy -->|本机 HTTP 6007| SSH[本地 SSH 隧道]
    SSH -->|SSH 加密连接| Cloud[AutoDL 回环 6006 / llama-server]
```

| 位置 | 条件 |
| --- | --- |
| 云端 | RTX PRO 6000 Blackwell 96GB，sm_120，约 116GB 系统内存，150GB 数据盘 |
| 编译环境 | 实测使用 CUDA Toolkit 13.0；编译器必须识别 CUDA 架构 120 |
| 模型 | Qwen3.5-122B-A10B UD-Q4_K_XL 三分片与对应 mmproj-F16.gguf |
| 本地 | 常开的 Windows 电脑，Python 3.13，Tailscale，带限流模块的 Caddy |
| 调用方 | 能访问 Funnel 域名的网络及 OpenAI 兼容客户端 |

真正的模型接口在云端 `127.0.0.1:6006`，不启用 AutoDL 公网 Web 转发。本地网关电脑只监听 `127.0.0.1:6007` 和 `127.0.0.1:8443`，不要添加绑定全部网卡的 SSH `-g` 或 Caddy 配置。

## 阶段一：云端准备、Blackwell 编译与模型参数

### 1.1 检查硬件和容器限制

在 AutoDL 控制台终端执行：

```bash
export PATH=/root/miniconda3/bin:/usr/local/cuda/bin:$PATH
export CUDACXX=/usr/local/cuda/bin/nvcc
nvidia-smi
nvcc --version
df -h /root/autodl-tmp
cat /sys/fs/cgroup/memory.max
cat /sys/fs/cgroup/memory.events
mkdir -p /root/autodl-tmp/qwen-deploy/private /root/autodl-tmp/qwen-deploy/logs
chmod 700 /root/autodl-tmp/qwen-deploy/private
```

容器可用内存以 cgroup 为准，不要拿宿主机总内存规划模型。A10B 表示每 token 的激活规模，完整 MoE 权重仍需存储和加载。

### 1.2 准备模型文件

模型下载页面：[魔搭社区 · unsloth/Qwen3.5-122B-A10B-GGUF](https://modelscope.cn/models/unsloth/Qwen3.5-122B-A10B-GGUF)。本教程使用其中的 **UD-Q4_K_XL 三个分片**和 **mmproj-F16.gguf 视觉投影**，不是原始 BF16 模型。

已有模型时只检查文件，不重复下载。需要下载时，在 AutoDL 云端执行下面的命令，**仅下载这四个文件，不下载整个仓库**：

```bash
python -m pip install --upgrade modelscope
modelscope download \
  --model unsloth/Qwen3.5-122B-A10B-GGUF \
  --revision master \
  --local_dir /root/autodl-tmp/models/Qwen3.5-122B \
  UD-Q4_K_XL/Qwen3.5-122B-A10B-UD-Q4_K_XL-00001-of-00003.gguf \
  UD-Q4_K_XL/Qwen3.5-122B-A10B-UD-Q4_K_XL-00002-of-00003.gguf \
  UD-Q4_K_XL/Qwen3.5-122B-A10B-UD-Q4_K_XL-00003-of-00003.gguf \
  mmproj-F16.gguf
```

这四个文件合计约 78GB；大文件下载建议在持久终端中执行，避免 SSH 断连终止下载。下载参数见 [ModelScope CLI 官方说明](https://github.com/modelscope/modelscope/blob/master/docs/source/command.md#download)。同一量化模型的 [Hugging Face 页面](https://huggingface.co/unsloth/Qwen3.5-122B-A10B-GGUF) 可作备用来源，不要把两份完整模型都留在数据盘上。

预期目录如下；仓库版本更新后，以实际文件名和模型卡为准：

```text
/root/autodl-tmp/models/Qwen3.5-122B/
├── UD-Q4_K_XL/
│   ├── Qwen3.5-122B-A10B-UD-Q4_K_XL-00001-of-00003.gguf
│   ├── Qwen3.5-122B-A10B-UD-Q4_K_XL-00002-of-00003.gguf
│   └── Qwen3.5-122B-A10B-UD-Q4_K_XL-00003-of-00003.gguf
└── mmproj-F16.gguf
```

启动时只指定第一片，其他分片留在同一目录。实测下载版本的第一片主要是元数据，体积很小；不能仅凭第一片小就判断下载损坏。150GB 数据盘不要同时保留多份完整权重。

### 1.3 编译固定版本

以下按全新目录演示；已有 llama.cpp 时保留原目录，不覆盖正在运行的二进制。基准提交：`db7654fe6d7538b54dd2fb055e362281edd88da4`。

```bash
cd /root/autodl-tmp
git clone https://github.com/ggml-org/llama.cpp.git
cd llama.cpp
git checkout db7654fe6d7538b54dd2fb055e362281edd88da4

cmake -S . -B build-sm120 \
  -DGGML_CUDA=ON \
  -DCMAKE_CUDA_ARCHITECTURES=120 \
  -DCMAKE_BUILD_TYPE=Release \
  -DLLAMA_BUILD_TESTS=OFF \
  -DLLAMA_BUILD_EXAMPLES=OFF \
  -DLLAMA_BUILD_SERVER=ON

cmake --build build-sm120 --config Release --target llama-server -j 8
./build-sm120/bin/llama-server --version
```

先用 8 个编译线程，避免按宿主机 CPU 数开满并行造成内存压力。[llama.cpp 编译文档](https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md)

兼容性提示：本教程固定的 llama.cpp 版本曾在 **Responses API 指定函数调用**中出现 `tool_choice` 格式转换问题，实测部署已通过本地补丁修复。若安装或升级后遇到同类问题，按 [API 兼容说明](docs/API.md#responses-api) 检查并应用适配补丁，重新编译、重启后验证；上游已修复时无需重复打补丁。普通 Chat Completions 不涉及这项修复。

### 1.4 默认启动参数

仓库的 [cloud/start-server.sh](cloud/start-server.sh) 使用以下配置：

```bash
llama-server \
  --model /root/autodl-tmp/models/Qwen3.5-122B/UD-Q4_K_XL/Qwen3.5-122B-A10B-UD-Q4_K_XL-00001-of-00003.gguf \
  --mmproj /root/autodl-tmp/models/Qwen3.5-122B/mmproj-F16.gguf \
  --alias qwen3.5-122b-a10b \
  --host 127.0.0.1 --port 6006 \
  --api-key-file /root/autodl-tmp/qwen-deploy/private/cloud-api-key \
  -c 786432 --parallel 3 --no-kv-unified \
  --threads 24 --threads-batch 24 --threads-http 8 \
  --n-gpu-layers 99 --n-cpu-moe 0 --fit off --flash-attn on \
  --cache-type-k bf16 --cache-type-v bf16 \
  --batch-size 512 --ubatch-size 128 \
  --cache-ram 0 --ctx-checkpoints 4 --jinja \
  --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0 \
  --presence-penalty 1.5 --repeat-penalty 1.0 \
  --n-predict 8192 --timeout 3600 --no-context-shift \
  --image-min-tokens 1024 --image-max-tokens 4096 --no-ui
```

这段用于说明完整参数；后面统一使用后台启动脚本，**不要重复执行来启动第二份模型**。内部 Key 通过文件加载，不放进进程命令行。

总上下文 786,432 分配给 3 个独立槽，每槽 262,144。每条序列仍在原生范围，不需要 YaRN；单人 512K 才需要扩展，见 [容量说明](docs/CAPACITY.md)。输出也占窗口，不能把整个槽都用作输入。

BF16 K/V 是本次实测选择，不能保证彻底消除重复输出。出现 OOM 时先排除第二份模型进程，再降低 ubatch、batch 或并发/上下文；不要直接增加显存已经接近上限的配置。[Qwen 模型卡](https://huggingface.co/Qwen/Qwen3.5-122B-A10B)、[Unsloth 推理说明](https://unsloth.ai/docs/models/qwen3.5)

## 阶段二：本地安装、私密配置与 SSH 隧道

### 2.1 安装本地依赖

在自己的 Windows 电脑安装 Python 3.13 和 [Tailscale](https://tailscale.com/download)，登录你自己的 Tailscale 账号。在 PowerShell 进入本仓库根目录后执行：

```powershell
python -m venv .venv
& .\.venv\Scripts\Activate.ps1
python -m pip install -r .\requirements.txt

New-Item -ItemType Directory -Force .\bin | Out-Null
curl.exe --fail --location --output .\bin\caddy-ratelimit.exe 'https://caddyserver.com/api/download?os=windows&arch=amd64&p=github.com%2Fmholt%2Fcaddy-ratelimit'
.\bin\caddy-ratelimit.exe version
.\bin\caddy-ratelimit.exe list-modules --versions
```

确认模块列表包含 `http.handlers.rate_limit`。标准 Caddy 不带此模块；下载服务会随时间更新版本，记录自己下载的版本并执行配置验证。本次实际运行环境使用过 Caddy 2.11.9 和限流模块 0.1.0。[限流模块项目](https://github.com/mholt/caddy-ratelimit)

后续新开 PowerShell 时先进入仓库根目录、激活相同虚拟环境。计划任务会保存此环境的 pythonw.exe 路径，电脑重启后不用打开终端维持服务。

### 2.2 写入自己的 SSH 信息并生成密钥

复制模板后，用文本编辑器填写自己的 SSH 命令和密码。只改本地 `ssh.txt`，不要把真实内容填入样例文件：

```powershell
Copy-Item -LiteralPath .\ssh.txt.example -Destination .\ssh.txt
notepad.exe .\ssh.txt
& 'C:\Program Files\Tailscale\tailscale.exe' status
```

`ssh.txt` 的两行格式如下：

```text
ssh -p 12345 root@YOUR_AUTODL_HOST
REPLACE_WITH_YOUR_SSH_PASSWORD
```

用自己 Tailscale 设备的真实 DNS 名称替换下面的占位主机名，不带 https 或路径：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\ops\setup-local.ps1 -FunnelHost 'your-device.your-tailnet.ts.net'
```

此步骤生成一把内部 Key 和三把独立调用方 Key，限制本地私密目录 ACL。再次对同一主机执行会保留已有 Key。所有值只写入被忽略的本地文件，不在终端输出。

### 2.3 从可信控制台核对 SSH 主机指纹

在 AutoDL 自己的可信控制台终端执行，而不是从不明网络弹窗抄写指纹：

```bash
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub -E sha256
```

把输出中 `SHA256:` 开头的指纹单独一行存入本地文件：

```powershell
notepad.exe .\ops\private\ssh-host-fingerprint.txt
```

首次连接会与此值核对后再固定 `known_hosts`。后续主机公钥变化会拒绝连接。迁移实例时先核实新的可信指纹，备份原信任文件后再有针对性地更新；不要清空所有 SSH 信任记录。

### 2.4 上传启动器与内部 Key

云端须已完成第 1.1 节目录创建。以下命令不会直接启动模型：

```powershell
python .\ops\remote.py .\cloud\check-env.sh --upload-key --put .\cloud\start-server.sh /root/autodl-tmp/qwen-deploy/start-server.sh --timeout 240
```

内部 Key 在云端以 600 权限保存。如果云端已有另一把内部 Key，脚本拒绝覆盖，避免把原服务锁死；应先确认两端配置，而不是强行覆盖。

### 2.5 隧道的等价原生命令

本仓库守护会启动自动重连隧道。下面仅解释它做什么，**不要与守护同时运行以争用 6007**：

```powershell
ssh -NT -p 12345 -L 127.0.0.1:6007:127.0.0.1:6006 -o ServerAliveInterval=20 -o ServerAliveCountMax=3 -o TCPKeepAlive=yes -o ExitOnForwardFailure=yes -o ConnectTimeout=10 root@YOUR_AUTODL_HOST
```

隧道脚本每 20 秒检查 SSH 往返，失败后约每 5 秒重连、重新解析地址；更新 `ssh.txt` 后会重建连接。密码不通过命令行参数传递。原生 SSH 本身不会无限自动重连。

## 阶段三：Caddy 鉴权、限流与本地守护

[Caddyfile](Caddyfile) 已包含完整可用配置。它只监听本机 HTTPS 8443，并按以下顺序处理请求：

1. 将完整 Bearer Key 映射为固定 client1/2/3 身份；不匹配返回 401。
2. 每把 Key 每分钟 6 次，三把合计每分钟 18 次；未认证请求单独限流，超过返回 429。
3. 只允许模型列表、Chat Completions 和有限 Responses 路由，管理接口返回 404。
4. 把上游鉴权替换为内部云端 Key，再代理到本机 6007，立即刷新流式内容。

固定身份桶避免伪造 IP 或随机 Key 无限创建限流桶。此配置限制请求数量，不限制每次推理的成本；仍应只将 Key 分配给可信调用方，并设置合理的客户端输出预算。

只验证配置，不启动第二份 Caddy：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\ops\start-gateway.ps1 -ValidateOnly
```

安装本地后台计划任务：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\ops\install-supervisor.ps1
```

它在当前用户登录后运行，约每 5 秒恢复退出的 Caddy/SSH，并每分钟尝试恢复守护自身；不创建空白终端窗口。电脑睡眠、注销当前用户或断网都会影响服务。不要再手动另起一份 Caddy。

## 阶段四：Funnel 公网 HTTPS

在本地 PowerShell 执行完整启动入口：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\ops\start-all.ps1
```

它会启用本地守护，启动/检查已开机实例上的模型，等待就绪，再执行：

```powershell
& 'C:\Program Files\Tailscale\tailscale.exe' funnel --bg --https=443 https+insecure://127.0.0.1:8443
& 'C:\Program Files\Tailscale\tailscale.exe' funnel status
```

首次使用按 Tailscale 提示由账号所有者启用 Funnel。后台模式不依赖命令行窗口保持打开。这里对自签名证书的跳过校验仅限固定的本机回环目标；调用方访问公网 HTTPS 时正常验证证书。

Funnel 挂在根路径，保留请求中的 `/v1`。不要额外加 `/v1` 挂载点或在 Caddy 中剥除它，否则可能重复或丢失路径。

```text
https://your-device.your-tailnet.ts.net/v1/chat/completions
  → Caddy 的 /v1/chat/completions
  → SSH 隧道
  → llama-server 的 /v1/chat/completions
```

Funnel 受账号权限、允许端口和带宽限制约束；当前网络也必须能到达其相关服务。[Tailscale Funnel 官方说明](https://tailscale.com/docs/reference/tailscale-cli/funnel)

## 阶段五：调用方接入与验收

为每个调用方分配独立 Key，并仅分发对应的 `ops/private/client-N-access.txt`。包含全部 Key 的 JSON 和 SSH 配置只留在部署端。

```text
协议：OpenAI Chat Completions
Base URL：https://your-device.your-tailnet.ts.net/v1
模型：qwen3.5-122b-a10b
API Key：对应调用方接入文件中的完整字符串，不含 Bearer 前缀
```

本地执行一次真实公网验证，脚本读取私密文件，不打印 Key：

```powershell
python .\ops\test-public.py --key-slot 1
```

预期结果：普通域名无 Key 401、公共中继无 Key 401、正确 Key 200、推理回答 56。脚本还会尝试公共 DNS；缓存中继可用于排查，但不能代替正常域名解析验证。

可选图片和思考流验收使用程序生成的红色图片，不上传你的照片：

```powershell
python .\ops\test-ready-public.py
```

期望图片回答 Red，并收到 thinking SSE 和最终答案 1776。不要在一分钟内反复运行测试，以免触发正常限流。

调用方可在 Bash 中执行以下验证，交互输入分配的 Key，不把真实值写进脚本：

```bash
BASE_URL='https://your-device.your-tailnet.ts.net/v1'
read -r -s -p 'API Key: ' QWEN_API_KEY
echo

# 无 Key 应为 401。
curl -i --max-time 30 "$BASE_URL/models"

# 含 Key 应为 200；从标准输入提供鉴权，避免 Key 出现在 curl 参数列表。
printf 'header = "Authorization: Bearer %s"\n' "$QWEN_API_KEY" |
  curl --config - -i --max-time 30 "$BASE_URL/models"
unset QWEN_API_KEY
```

更多图片请求、输出预算、思考流和 Responses 边界见 [通用 API 使用说明](docs/API.md)。日常启停和网络切换后重连见 [运维手册](docs/OPERATIONS.md)。

## 提交前检查

本仓库的真实配置、密钥、日志、证书、二进制和权重均应留在 `.gitignore` 覆盖的本地路径。提交前执行：

```powershell
git status --short
python .\tools\check-secrets.py --staged
```

历史扫描及注意事项见 [安全说明](docs/SECURITY.md)。不要使用 `git add -f` 强行加入被忽略的私密文件。
