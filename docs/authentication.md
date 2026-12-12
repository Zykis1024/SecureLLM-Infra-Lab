# 本地 API Key 身份认证

## 信任边界

认证回答“调用方持有哪一个已注册的凭据”。授权决定这个身份能使用哪些资源。本阶段采用简单的统一访问规则，所有已注册身份可申请聊天额度，未实施角色或租户权限。`client_id` 来自服务端注册表，例如 client-a。每次 HTTP 请求另有一个独立 UUID，失败请求也可通过它定位。

本机采用 HTTP Bearer，方便兼容通过 Authorization 传值的模型客户端。持有密钥就能代表相应逻辑调用者，因此只使用本项目专用、可丢弃的测试值。聊天 API 接受一个 Authorization 字段，认证方案名大小写不敏感，后接一个空格和 43–128 个 URL 安全字符（英文字母、数字、下划线或连字符）。请求体、查询字符串和客户端声明的身份均不能决定调用者。

[认证实现](../app/access/authentication.py)计算一次 SHA-256 校验值，用 hmac.compare_digest 遍历受限注册表，返回只含 client_id 的冻结对象。原始认证头在进入下游应用前移除。应用只保存校验材料。该设计用于至少 32 字节随机源生成的机器密钥，不适合人类密码。摘要也需要保护，禁止提交、打印或作为限流键。

## 建立隔离的开发环境

最简单的方式是按 [README](../README.md) 运行 `tests.live_access`。它用 `secrets.token_urlsafe(32)` 为每个测试身份生成独立临时值，只有测试客户端持有原文。服务子进程只接收摘要和限流设置，测试结束后退出。没有硬编码账号密钥，不需要输入任何第三方凭据。

若需手动启动独立服务，在无命令跟踪的本地 Bash 或 zsh 中执行下面的命令。使用本地密码管理器保存的、专供此实验的随机 URL 安全值。提示输入时只在终端隐式输入，不要把值写进命令或传给聊天。命令替换只把摘要映射赋给当前 shell 的变量。

```bash
export SECURELLM_RATE_LIMIT_REQUESTS=60
export SECURELLM_RATE_LIMIT_WINDOW_SECONDS=60
SECURELLM_API_KEY_DIGESTS="$(.venv/bin/python -c '
import getpass, hashlib, json, re
key = getpass.getpass("Local test key: ")
if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", key):
    raise SystemExit("invalid local test key format")
print(json.dumps({"client-a": hashlib.sha256(key.encode()).hexdigest()}))
')"
export SECURELLM_API_KEY_DIGESTS
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

仅在带交互终端的本机使用。不要单独执行命令替换中的 Python 片段。停止服务后在同一终端运行

```bash
unset SECURELLM_API_KEY_DIGESTS SECURELLM_RATE_LIMIT_REQUESTS SECURELLM_RATE_LIMIT_WINDOW_SECONDS
```

清除测试客户端中的授权状态，删除不再使用的临时测试值。进程环境仍受本机权限边界约束。`.env.example` 可提交，`.env` 及其本地派生文件不可提交，程序不会自动读取 dotenv。

## 配置校验

[配置模块](../app/access/config.py)只读取三项变量。`SECURELLM_API_KEY_DIGESTS` 为必填 JSON 对象，逻辑结构为 `{"client-a":"<摘要占位符>","client-b":"<另一摘要占位符>"}`。占位符不可直接运行。每个值必须是 64 个小写十六进制字符。配置最长 32,768 个字符，最多 128 个身份，ID 为 1–64 个小写 ASCII 字母、数字、下划线或连字符。拒绝重复键、重复摘要、未知嵌套结构和空注册表。请求与时间上限见[限流手册](rate-limiting.md)。

应用启动时加载一次。缺失、空表、其他格式错误及额度配置错误分别产生 auth_config_missing、auth_registry_empty、auth_config_invalid 和 rate_limit_config_invalid。启动终止，错误只包含固定类别。变更身份时先审核新注册表，协调客户端更新后重启，旧进程需要停止。当前没有在线吊销、自动轮换和跨实例一致性机制。

## 请求结果

|结果|HTTP 与事件|
|---|---|
|成功|关联 client_id，进入限流|
|缺失、格式错误、重复或不匹配|401 invalid_api_key，WWW-Authenticate 提示 Bearer，跳过额度和模型|
|组件不可用|503 authentication_unavailable，停止请求|

审计允许受控的合成 ID，不记录认证头、原文、摘要、前后缀及完整环境。日志查阅权限仍须控制。未来正式部署需独立评估 TLS、密钥管理服务、最小权限、撤销与轮换、统一身份管理和公开文档的访问范围。

## 材料管理

API Key 是应用提交的秘密值，Bearer 表示持有该值即可使用相应身份。逻辑 ID 只是名称，任何人都能声明一个名称，因此网关自行验证并映射。401 的 WWW-Authenticate 提示客户端使用的认证方案，响应不透露具体失败原因。

仓库包含历史和各个克隆，日志也可能被复制到归档与采集系统。写入后，删除当前文件无法收回已有副本。只在客户端短暂使用原文可减少长期暴露。服务端摘要仍能用来验证猜测，须限制访问。未来可以由 Secret Manager 提供具有版本管理的校验材料，由统一 IAM 处理身份生命周期与授权，另行设计双版本过渡和故障处理。

## Phase 3.4 · 容器运行验证

网关验收按轮生成合成身份，仅按环境变量名称传入容器。不要将一次性测试值写入运行策略、镜像或证据。Docker 管理者仍可读取容器环境，详见[配置生命周期](docker-runtime-configuration.md)。
