# 通用 API 使用与兼容边界

## 接入参数

```text
Base URL: https://your-device.your-tailnet.ts.net/v1
Model: qwen3.5-122b-a10b
API Key: 对应调用方的独立 Key，不含 Bearer 前缀
```

若客户端分别要求 Host 和 Path：Host 填 HTTPS 域名，Path 填 `/v1/chat/completions`；不要把 `/v1` 拼两次。OpenAI-compatible 代表接口形状兼容，不代表支持 OpenAI 平台的全部托管能力。

## Chat Completions

下面使用 Python 标准库，不依赖特定厂商 SDK。先将自己的 Base URL 和 Key 放入当前终端环境变量；实际值不要写进仓库。

```python
import json
import os
import urllib.request

body = {
    'model': 'qwen3.5-122b-a10b',
    'messages': [{'role': 'user', 'content': '用一句话解释什么是 SSH 隧道。'}],
    'max_tokens': 1024,
    'chat_template_kwargs': {'enable_thinking': False},
}
request = urllib.request.Request(
    os.environ['QWEN_BASE_URL'].rstrip('/') + '/chat/completions',
    data=json.dumps(body).encode('utf-8'),
    headers={
        'Authorization': 'Bearer ' + os.environ['QWEN_API_KEY'],
        'Content-Type': 'application/json',
    },
)
with urllib.request.urlopen(request, timeout=180) as response:
    result = json.load(response)
print(result['choices'][0]['message']['content'])
```

默认输出预算为 8192 tokens；请求可显式指定预算，但输入、思考、最终答案共同受每槽窗口限制。不要把 256K 当作可额外输出 256K，也不要为简单问题无条件预留超大输出预算。

## 图片输入

云端必须加载匹配的 mmproj，客户端必须实际发送图片内容，不能只发送本地图片路径或附件占位文字。Chat Completions 的内容数组使用：

```json
{
  "role": "user",
  "content": [
    {"type": "text", "text": "逐字抄写图片第一行。"},
    {"type": "image_url", "image_url": {"url": "data:image/png;base64,REPLACE_WITH_IMAGE_BASE64"}}
  ]
}
```

Gateway 限制请求体 32MB。多图、大图会占视觉 token、上下文与显存；先用一张小图验收，再增加负载。客户端有图片能力开关时，需要明确启用；模型口头回答“不能看图”本身不是接口能力证明。

## 思考和流式输出

```json
{
  "model": "qwen3.5-122b-a10b",
  "messages": [{"role": "user", "content": "计算 37 × 48，给出结果。"}],
  "stream": true,
  "stream_options": {"include_usage": true},
  "max_tokens": 8192,
  "chat_template_kwargs": {"enable_thinking": true}
}
```

分别读取 SSE 的 `delta.reasoning_content` 与 `delta.content`。客户端不展示前者时，会等到最终答案才看到内容。长输入在预填充结束前通常没有思考文本输出；保活事件、空片段、角色字段不能算作首个思考或答案 token。

缓存命中减少重复输入处理时间，但不减少输入对上下文窗口的占用。工具目录、系统提示和聊天历史也都计入输入；压缩聊天历史不能自动移除每次重新附加的大型工具定义。

## Responses API

网关允许以下路由：

```text
GET  /v1/models
POST /v1/chat/completions
POST /v1/responses
POST /v1/responses/input_tokens
```

本教程固定的 llama.cpp 提交曾在 Responses 指定函数调用中出现 `tool_choice` 转换问题：没有把扁平函数名转换为 Chat Completions 要求的嵌套形式。实测部署已应用本地修复，并验证指定函数调用、流式返回和工具结果回传。仓库提供对应的 [版本限定补丁](../patches/llama-responses-tool-choice.patch)；新装或升级后若遇到同类问题，记得核对、修复并重新编译与重启，不要直接假定所有版本都已修好。

在全新源码目录、构建之前执行。先设置教程仓库在云端的实际路径：

```bash
TUTORIAL_DIR=/root/autodl-tmp/qwen3.5-122b-a10b-deployment
cd /root/autodl-tmp/llama.cpp
git apply --check "$TUTORIAL_DIR/patches/llama-responses-tool-choice.patch"
git apply "$TUTORIAL_DIR/patches/llama-responses-tool-choice.patch"
cmake --build build-sm120 --config Release --target llama-server -j 4
```

如果尚未做 CMake 配置，应用补丁后回 README 完成 CMake 配置和构建。新版本上补丁无法应用时先检查上游实现，不强行修改或覆盖正在运行的二进制。

已有部署曾验证普通文本、SSE、指定函数调用和完整工具结果回放。服务是无状态兼容路径：客户端应重发完整输入与工具结果，不依赖 `previous_response_id`。OpenAI 托管联网搜索、原生 namespace/custom 工具等没有在此实现中提供；Anthropic `/v1/messages`、管理端点和其他路径也没有通过网关开放。

可选验收：

```powershell
python .\ops\test-responses.py --public
```

测试包含多次请求；前面刚跑过大量测试时，先等一分钟避开正常限流。不要仅因为客户端写着“OpenAI 兼容”就假定全部功能都可用。
