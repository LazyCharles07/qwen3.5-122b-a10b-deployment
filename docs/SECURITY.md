# 凭据保护与公开发布检查

## 文件归属

| 内容 | 位置 | Git 策略 |
| --- | --- | --- |
| SSH 命令和密码 | ssh.txt | 忽略，只提供 ssh.txt.example |
| 云端内部 Key、调用方 Key | ops/private/gateway-secrets.json | 整个 private 目录忽略 |
| 单人接入说明、备份和认证映射 | ops/private/ | 忽略，不公开 |
| SSH 指纹、known_hosts、PID、私有 CA | ops/private/ | 忽略，不公开 |
| 真实 Funnel 设备名 | ops/funnel-host.txt | 忽略，公开文档用占位符 |
| 本地限流配置 | ops/gateway-profile.json | 忽略，由初始化脚本生成 |
| 请求日志、网络报告和原始压测记录 | ops/logs/ | 忽略 |
| Caddy 二进制、模型权重 | bin/、models/、GGUF 文件 | 忽略，按教程自行获取 |

`.gitignore` 写的是文件路径和模式，**不要把实际密码或 Key 写进 `.gitignore` 本身**。它也不能自动移除已跟踪文件或 Git 历史中的秘密。

## 网络与鉴权边界

- 云端只绑定回环，SSH 隧道只绑定本机回环，不启用 AutoDL 公网模型端口。
- 调用方 Key 与内部 Key 分离，Caddy 验证后改写上游 Authorization。
- 只有白名单 API 可达，Caddy 管理 API 关闭，公网不开放 slots/props 等模型管理路径。
- TLS 私钥和内部 CA 只在被忽略的私密目录；本机自签名不要求调用方跳过公网证书验证。
- 限流降低请求滥用风险，但 Key 持有人仍可提交很长的合法推理任务。Key 仅分给可信使用者，并保留轮换能力。
- 本地管理员或设备被入侵后可能读取进程环境和文件；因此本地系统本身也要保护。

## 提交与历史检查

暂存之后、提交之前执行：

```powershell
git status --short
git diff --cached --stat
python .\tools\check-secrets.py --staged
```

检查所有已跟踪文件和已有历史：

```powershell
python .\tools\check-secrets.py --history
git ls-files
```

检查程序拒绝常见凭据/日志/二进制路径，并检查真实密钥形态、私钥、实际 Funnel 主机名和 AutoDL SSH 地址。只报告文件名、规则及行号，不输出匹配到的秘密。它是本仓库的静态检查，不是通用秘密检测器，也不能保证识别任意形式的短密码。

修改凭据生成或轮换逻辑后，可执行离线测试，不会连接 AutoDL 或启动网关：

```powershell
python -m unittest discover -s tests -v
```

合成测试数据保留在被忽略的 `ops/private/tests/`，不自动删除，也不使用生产密钥。

新增配置模板时，只填清楚的占位符；不要使用真实环境配置复制后“只改一部分”的方式做样例。原始日志不要先提交再删。

若秘密已经提交或公开，先撤销/轮换，再处理 Git 跟踪和历史；删掉最新版本文件不能使旧秘密失效。不要在未确认协作者状态时自行强推改写历史。

## 本次公开版的处理范围

公开版从独立目录创建，保留现有运行目录及私密配置，不迁移或重启生产服务。个人 SSH 地址、Funnel 域名、用户目录、实际 Key、个人邮箱及原始日志不属于公开内容；只有通用教程、可移植脚本、模板和脱敏的实测汇总进入提交。
