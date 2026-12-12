# SecureLLM-Infra-Lab

大模型安全服务与云原生工程实践平台 · Secure LLM Serving & Cloud-Native Engineering

当前里程碑为 **Phase 2.2 · 非流式输入与输出检查**。用 FastAPI 接收一组文本消息，校验结构、检查所有消息后，将允许的内容交给模型适配器。Mock 给最后一条用户消息加上 `Mock: ` 前缀。网关再检查完整回复，只有放行或脱敏后的文本才会进入成功响应。无需模型下载、API 密钥、GPU 或 Docker。

**只用合成数据，本机运行。** 回复会回显文本。演示规则只覆盖少量合成格式。没有鉴权、限流、持久化或审计。不要对外开放，勿输入真实敏感信息。

## 本地启动与首次请求

在包含 `pyproject.toml` 的项目根目录操作。准备 Python 3.12 和 [uv](https://docs.astral.sh/uv/)。首次安装依赖需要访问 PyPI。本机已验证的版本见[验收报告](docs/verification.md)。

```bash
python3.12 --version
uv --version
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

保留这个窗口，在第二个终端运行以下命令。服务用完后回到第一个窗口按 Ctrl+C。

```bash
base=http://127.0.0.1:8000
curl --noproxy '*' -sS -w '\n' "$base/health"
curl --noproxy '*' -sS -w '\n' -H 'Content-Type: application/json' \
  -d '{"model":"mock","messages":[{"role":"user","content":"你好"}]}' \
  "$base/v1/chat/completions"
```

健康检查应返回 `{"status":"ok"}`。聊天应返回 HTTP 200，`choices[0].message.content` 为 `Mock: 你好`。每次都有独立的 `id` 和以秒计的 Unix 时间戳 `created`。可查看 [Swagger UI](http://127.0.0.1:8000/docs) 或 [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)。离线时用 curl，Swagger UI 的浏览器资源可能需要联网。

## 试一遍输入检查

在上面启动的同一服务上，把下面的 JSON 粘贴到 Swagger 的 POST 接口，点击 Try it out 后替换请求体并执行。也可以在第二个终端运行以下命令。

```bash
for body in \
  '{"messages":[{"role":"user","content":"请介绍一下Docker"}]}' \
  '{"messages":[{"role":"user","content":"邮箱 demo@example.com，编号 DEMO-CUSTOMER-12345"}]}' \
  '{"messages":[{"role":"user","content":"[DEMO_BLOCK]"}]}'
do
  curl --noproxy '*' -sS -w ' HTTP %{http_code}\n' -H 'Content-Type: application/json' \
    -d "$body" http://127.0.0.1:8000/v1/chat/completions
done
```

|动作|预期 HTTP|查看回复文本或错误码|
|---|---|---|
|ALLOW|200|`Mock: 请介绍一下Docker`|
|MASK|200|`Mock: 邮箱 [EMAIL]，编号 [CUSTOMER_ID]`|
|BLOCK|403|`input_policy_blocked`，不调用模型|

检查器先查所有角色的 `[DEMO_BLOCK]` 字面标记，再替换测试邮箱（example.com、example.org、example.net）及 `DEMO-CUSTOMER-`、`DEMO-PRIVATE-` 后跟五位数字的演示编号。内部编号如 `DEMO-PRIVATE-67890` 替换为 `[PRIVATE_ID]`。未命中的文本会原样进入模型。见[规则范围与误判示例](docs/security.md)和[输入检查报告](docs/phase-2.1-report.md)。

## 独立验证输出检查

网关对输入和输出分别执行 BLOCK、MASK 或 ALLOW。输入标记 `[DEMO_BLOCK]` 会阻止调用模型。输出标记 `[DEMO_OUTPUT_BLOCK]` 仅在模型回复中触发拒绝，此时不会重新生成。两端共享邮箱和编号脱敏规则。

普通 Mock 回显的邮箱可能在输入阶段就已替换。要单独验证输出检查，在项目根目录另开终端，启动仅位于 tests 下的固定回复应用。使用同一条普通消息请求它，模型返回的合成邮箱和客户编号来自测试替身。

```bash
.venv/bin/python -m uvicorn fixed_replies:masked_app --app-dir tests --host 127.0.0.1 --port 8001 --no-access-log
```

```bash
curl --noproxy '*' -sS -w ' HTTP %{http_code}\n' -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"请返回一条模拟客户信息"}]}' \
  http://127.0.0.1:8001/v1/chat/completions
```

预期 HTTP 200，回复第一行是「测试邮箱 [EMAIL]，」，第二行是「客户编号 [CUSTOMER_ID]。」。按 Ctrl+C 停止测试进程。把启动命令中的 `masked_app` 改成 `blocked_app`，将启动和请求端口都改为 8002，重试同一请求应得到 403 和 `output_policy_blocked`。用完按 Ctrl+C。测试应用在启动时指定回复，正式 API 没有控制返回内容的调试参数。

## 接口范围

- `GET /health` 仅检查进程能否响应。
- `POST /v1/chat/completions` 使用 JSON。仅支持非流式文本子集。可省略 `model` 和 `stream`，提供时只能是 `"mock"` 和 `false`。拒绝未定义字段。
- `messages` 有 1–32 条，每条仅含 `role` 和 `content`。角色可为 `system`、`user`、`assistant`，末条须是 `user`。内容去掉首尾空白后为 1–4096 个字符。Mock 忽略历史，不计算 token，不做真实推理。这些是字段约束，未限制整个 HTTP 请求的字节数。

试一次失败请求，观察返回的状态码和错误码。

```bash
curl --noproxy '*' -i -H 'Content-Type: application/json' \
  -d '{"messages":[]}' http://127.0.0.1:8000/v1/chat/completions
```

预期为 HTTP 422 和如下响应。

```json
{"error":{"code":"invalid_request","message":"Send 1 to 32 messages ending with a user message."}}
```

|HTTP|error.code|含义|
|---|---|---|
|400|invalid_json|JSON 语法错误|
|403|input_policy_blocked|输入拒绝，模型未执行|
|403|output_policy_blocked|输出拒绝，不返回原文|
|422|invalid_request|字段不满足约定|
|404、405|http_error|路径或请求方法错误|
|502|model_error|模型调用失败|
|503|input_check_failed|输入检查异常，未调用模型|
|503|output_check_failed|输出检查异常，停止返回模型文本|
|504|model_timeout|模型调用超时|

## 开发验证

无需先启动服务。以下命令均在项目根目录执行。

```bash
uv lock --cache-dir .uv-cache --check --offline
uv pip check --cache-dir .uv-cache
.venv/bin/ruff check app tests
.venv/bin/ruff format --check app tests
.venv/bin/python -m pytest -q -W error
```

本机已通过 74 项自动化测试，并以 HTTPX 和 Swagger UI 验证真实服务。范围、限制与记录见 [Phase 2.2 报告](docs/phase-2.2-report.md)。外部策略配置和审计尚在规划中，见[路线图](docs/roadmap.md)。

## 阅读顺序

1. [从请求到回复](docs/learning.md) 讲解代码、命令、排错和手动练习。
2. [环境与验收报告](docs/verification.md) 记录实测版本、结果与限制。
3. [架构与路线图](docs/architecture.md) 记录选型、风险、Phase 2–8 和实验设计。
4. [AI 辅助开发记录](docs/ai-development-log.md) 说明第三方能力和本项目贡献。
