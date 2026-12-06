# 启动、关闭与维护

所有本地命令在本仓库根目录的 Windows PowerShell 执行；先激活部署时使用的 Python 环境：

```powershell
& .\.venv\Scripts\Activate.ps1
```

本仓库的公开版启动脚本会自动启用本地计划任务并恢复 Funnel。它与原始部署记录中的旧版启动器不同；不要把此目录直接作为第二套网关启动。

## 1. 日常完整启动

先在 AutoDL 控制台启动现有实例，确认 SSH 信息与本地 `ssh.txt` 一致。保持 Tailscale 已连接，然后执行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\ops\start-all.ps1
```

也可以双击根目录的 `Start-Qwen.cmd`；前提是 `python.exe` 指向已安装依赖的环境。如果使用虚拟环境，优先从激活后的 PowerShell 启动。

启动器检查云端已有进程，避免重复加载模型；等待就绪后才启用 Funnel。若看到启动失败，保留错误，不要连续另开多个模型进程。

## 2. 暂停分享，但保留模型

```powershell
& 'C:\Program Files\Tailscale\tailscale.exe' funnel --https=443 off
& 'C:\Program Files\Tailscale\tailscale.exe' funnel status
```

此时只是公网入口关闭，本地后台和 AutoDL 实例仍然运行。恢复公网入口：

```powershell
& 'C:\Program Files\Tailscale\tailscale.exe' funnel --bg --https=443 https+insecure://127.0.0.1:8443
```

## 3. 全部停止本项目，再关闭云端

先让正在生成的回答结束，然后执行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\ops\stop-local.ps1
```

也可双击 `Stop-Qwen.cmd`。脚本按顺序关闭 Funnel、禁用并结束 `QwenDormGateway` 任务、核对 PID 命令行后停止本工程的守护/SSH/Caddy。它不删除文件，不停止其他项目的 Python，也不关闭 Windows 的 Tailscale 服务。

**随后到 AutoDL 控制台关闭计算实例，确认已关机。不要选择删除或释放实例。** 本仓库没有实例关机 API；关闭模型进程、SSH 或浏览器均不等于实例关机。

下次使用时先在 AutoDL 控制台开机，再执行第 1 节。计划任务和公网入口会恢复。

只结束 Caddy/SSH 不足以停用服务：守护会在约 5 秒内恢复它们；只结束计划任务而不禁用，也可能被每分钟触发器恢复。

## 4. 关闭 VPN 或切换网络后重连

TUN 指其他代理软件的隧道模式，不是 Tailscale 自己的虚拟网卡。已有“热点 + 关闭 TUN”的成功记录；完全退出代理软件、不同运营商以及校园网需分别验证，不能互相推断。

完全退出代理软件前先关闭其系统代理，防止系统仍指向已经退出的本机代理端口。Tailscale 保持连接。切换网络后先等约 45 秒；已断开的流式回答需要重新发送。

本地后台原本正常运行时，可以只重建连接，不重启云端模型：

```powershell
Enable-ScheduledTask -TaskName 'QwenDormGateway' | Out-Null
Start-ScheduledTask -TaskName 'QwenDormGateway'
Start-Sleep -Seconds 10
python .\ops\restart-local-workers.py
```

如果 PID 文件缺失、进程不存在或身份不匹配，保留错误并执行第 1 节完整启动，不删除 PID 文件或批量结束 Python。

在对应网络、对应 TUN 状态下选择一个测试入口：

```powershell
.\Test-Hotspot-NoTUN.cmd
# 校园网先完成网页认证，再按实际 TUN 状态选择：
# .\Test-Campus-NoTUN.cmd
# .\Test-Campus.cmd
```

等待 RESULT 和报告路径输出后再关闭窗口。报告只用于本地排错，不上传公开仓库。连接失败时区分 SSH、DNS、Funnel 中继和模型加载，反复重启模型不能解决网络阻断。

## 5. 更换一位朋友的 API Key

一把内部 Key 对应云端鉴权，三把朋友 Key 对应三个独立限流身份：

| 编号 | 本地 JSON 字段 | 单独分发的文件 |
| --- | --- | --- |
| 1 | FRIEND_API_KEY | ops/private/friend-1-access.txt |
| 2 | FRIEND_API_KEY_2 | ops/private/friend-2-access.txt |
| 3 | FRIEND_API_KEY_3 | ops/private/friend-3-access.txt |

先暂停公网入口并等待生成结束。在本地后台仍运行的情况下，更换朋友 1：

```powershell
& 'C:\Program Files\Tailscale\tailscale.exe' funnel --https=443 off
python .\ops\rotate-friend-key.py --slot 1
```

确认脚本无报错，再执行：

```powershell
python .\ops\restart-local-workers.py
& 'C:\Program Files\Tailscale\tailscale.exe' funnel --bg --https=443 https+insecure://127.0.0.1:8443
python .\ops\test-public.py --key-slot 1
```

新 Key 在对应接入文件中，脚本不打印密钥。它会先备份旧配置并同步更新接入说明；Caddy 重启后旧 Key 不再通过新请求鉴权，其他两把朋友 Key 和云端内部 Key 保持不变。换朋友 2/3 时同时改两个命令的编号。

只有内部 Key 泄露时才需要更换 `CLOUD_API_KEY`。这需要备份并同步修改本地 JSON 和云端 `private/cloud-api-key`，然后重启云端模型与本地 Caddy；`remote.py --upload-key` 遇到不同的现有值会拒绝覆盖，不是内部 Key 轮换工具。

## 6. 查看状态与报错

```powershell
Get-ScheduledTask -TaskName 'QwenDormGateway' | Select-Object TaskName, State
Get-NetTCPConnection -State Listen |
    Where-Object LocalPort -In 6007,8443 |
    Select-Object LocalAddress,LocalPort,OwningProcess
& 'C:\Program Files\Tailscale\tailscale.exe' status
& 'C:\Program Files\Tailscale\tailscale.exe' funnel status
```

| 现象 | 检查方向 |
| --- | --- |
| 正常运行 | 任务 Running，端口只在 127.0.0.1 监听，公网测试 PASS |
| 已停止本地后台 | 任务 Disabled，本工程 6007/8443 不再监听，Funnel 已关闭 |
| Ready | 任务当前没运行，不代表模型就绪 |
| 401 | Key 是否正确、轮换后是否重启 Caddy |
| 429 | 等待限流窗口；每把 Key 6 次/分钟，总计 18 次/分钟 |
| 404 | 路径是否重复 /v1，客户端是否使用未开放的接口 |
| 502 | 本地 SSH 是否恢复、云端实例是否开机 |
| 503 | 模型是否仍在加载或暂不可用 |
| DNS/TLS/连接超时 | 当前网络、代理残留、Tailscale、Funnel |

本地日志位于 `ops/logs`。保持电脑联网、用户登录，避免睡眠。Tailscale 窗口和启动终端都可以关闭，后台服务不依赖编码客户端或浏览器。
