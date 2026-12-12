# SecureLLM-Infra-Lab

大模型安全服务与云原生工程实践平台 · Phase 2.4

FastAPI 网关给一次聊天分配请求 ID，认证调用者，按身份检查滑动窗口额度，再校验消息、处理输入、调用 Mock 并检查完整输出。审计流仅记录必要元数据。

**接口变更**　`POST /v1/chat/completions` 现在要求 `Authorization: Bearer <API_KEY>`。JSON 请求与成功响应格式保持不变。旧客户端必须补充认证头。仅使用合成数据，在回环地址运行单个 Worker。Mock 会回显未命中规则的内容，切勿使用真实个人信息或第三方密钥。

## 首次运行

在仓库根目录准备 Python 3.12 和 [uv](https://docs.astral.sh/uv/)。首次同步需要 PyPI 或完整缓存。

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -m pytest -q -W error
.venv/bin/python -m tests.live_access
.venv/bin/python -m tests.live_audit
```

两个真实 HTTP 验收入口在 macOS 上采用临时目录、动态回环端口和隔离的随机测试身份，需要本地端口监听权限。结束时自动停止临时进程并清理文件。前者覆盖认证、拒绝、恢复和并发，后者覆盖全部原有策略和固定输出场景。没有预置可登录的密钥。

### 在一个临时服务中试一次成功请求

以下命令生成本次专用身份，客户端在内存中添加请求头，服务端只接收摘要配置。代码会核对审计事件并关闭临时服务。

```bash
.venv/bin/python - <<'PY'
from tests.live_access import A, instance, post
with instance(3, 10) as (client, expected):
    rid, record = post(client, A, "你好")
    expected[rid] = record
    print("Request ID", rid, "HTTP", record[1], "Remaining", record[2])
PY
```

预期为 200，回复文本 `Mock: 你好`，剩余额度 2。`post` 会检查回复内容。普通聊天的 JSON 形如

```json
{"model":"mock","messages":[{"role":"user","content":"你好"}]}
```

### 启动独立服务

按[认证手册](docs/authentication.md)在本机设置服务端摘要注册表。缺少有效配置时，默认应用会在启动前停止。`.env.example` 只展示变量名称，不会自动加载。

|变量|用途|
|---|---|
|`SECURELLM_API_KEY_DIGESTS`|必填，逻辑调用者 ID 到 SHA-256 校验摘要的 JSON 映射|
|`SECURELLM_RATE_LIMIT_REQUESTS`|每个调用者的窗口额度，默认 60|
|`SECURELLM_RATE_LIMIT_WINDOW_SECONDS`|窗口长度，默认 60 秒|

```bash
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

另开终端测试公开健康检查和缺失认证的聊天请求。前者返回 `{"status":"ok"}`，后者返回 401，包含 `WWW-Authenticate: Bearer` 与 `X-Request-ID`。

```bash
curl --noproxy '*' -i http://127.0.0.1:8000/health
curl --noproxy '*' -i -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"你好"}]}' \
  http://127.0.0.1:8000/v1/chat/completions
```

[Swagger UI](http://127.0.0.1:8000/docs) 和 [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) 可直接查看。Swagger 中选择 **Authorize → BearerAuth**，仅输入本项目临时测试值，执行完后 **Logout**，不要复制附带凭据的命令或截图。浏览器资源可能需要联网。用完按 Ctrl+C 关闭服务。

## 行为与错误

只接受 `model=mock`、`stream=false`，两项均可省略。`messages` 允许 1–32 条，每条仅有 role 和 content，角色为 system、user 或 assistant，最后一条必须为 user。正文去掉首尾空白后为 1–4096 个字符。当前没有整个 HTTP 请求的字节数上限。

默认策略 1.0.0 先检查所有角色的 `[DEMO_BLOCK]`，对 example.com、example.org、example.net 模拟邮箱和两种五位演示编号执行替换。输出阶段独立处理模型新生成的字段，遇到 `[DEMO_OUTPUT_BLOCK]` 返回 403。替换示例为 `demo@example.com` → `[EMAIL]`、`DEMO-CUSTOMER-12345` → `[CUSTOMER_ID]` 和 `DEMO-PRIVATE-12345` → `[PRIVATE_ID]`。更改 [YAML](config/security.yaml) 后重启生效。

|HTTP|error.code|处理|
|---|---|---|
|400 / 422|invalid_json / invalid_request|通过准入后解析和校验失败|
|401|invalid_api_key|认证缺失或无效，不消耗额度|
|403|input_policy_blocked / output_policy_blocked|内容策略拒绝，已消耗额度|
|404 / 405|http_error|未知路径或不支持的方法|
|429|rate_limit_exceeded|保留额度状态，按 Retry-After 秒数等待|
|500|internal_error|发送响应前的其他内部异常|
|502 / 504|model_error / model_timeout|模型调用失败或超时|
|503|authentication_unavailable / rate_limit_unavailable|认证或额度组件不可用，停止处理|
|503|input_check_failed / output_check_failed|内容检查不可用，停止处理|

认证成功并完成额度判定后，`X-RateLimit-Limit`、`X-RateLimit-Remaining` 表示本项目的窗口上限和判定后余额。一次准入只扣一次，模型重试不另扣。429 示例响应体如下。

```json
{"error":{"code":"rate_limit_exceeded","message":"Too many requests. Please retry later."}}
```

用响应头 `X-Request-ID` 在 JSON 行中关联身份、额度、输入、输出及完成阶段。服务端逻辑 `client_id` 可跨请求复用。认证拒绝事件无可信身份。禁止在日志中保存凭据、摘要及消息正文。

## 开发验证与资料

```bash
uv lock --cache-dir .uv-cache --check --offline
uv pip check --cache-dir .uv-cache
.venv/bin/ruff check app tests
.venv/bin/ruff format --check app tests
.venv/bin/python -m pytest -v -W error
```

- [Phase 2.4 验收报告](docs/phase-2.4-report.md) · [Phase 2.3 基线](docs/phase-2.3-report.md) · [环境](docs/verification.md)
- [认证](docs/authentication.md) · [限流](docs/rate-limiting.md) · [内容策略](docs/policy-configuration.md) · [审计](docs/audit-logging.md)
- [架构](docs/architecture.md) · [安全边界](docs/security.md) · [学习](docs/learning.md) · [AI 开发记录](docs/ai-development-log.md) · [路线图](docs/roadmap.md)

当前只有本机单进程、非流式 Mock、有限模拟数据规则和尽力审计。尚未提供生产密钥托管、完整身份生命周期、分布式额度、审计持久化或真实模型推理。不要直接对公网开放。
