# SecureLLM-Infra-Lab

大模型安全服务与云原生工程实践平台 · Secure LLM Serving & Cloud-Native Engineering

当前里程碑为 **Phase 1 · 本地 Mock 网关**。用 FastAPI 接收一组文本消息，校验后交给可替换的模型适配器。Mock 给最后一条用户消息加上 `Mock: ` 前缀。无需模型下载、API 密钥、GPU 或 Docker。

**只用合成数据，本机运行。** 回复会回显文本。当前没有鉴权、限流、输入输出安全策略、持久化或审计。不要对外开放，勿输入真实敏感信息。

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
|422|invalid_request|字段不满足约定|
|404、405|http_error|路径或请求方法错误|
|502|model_error|模型调用失败|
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

## 阅读顺序

1. [从请求到回复](docs/learning.md) 讲解代码、命令、排错和手动练习。
2. [环境与验收报告](docs/verification.md) 记录实测版本、结果与限制。
3. [架构与路线图](docs/architecture.md) 记录选型、风险、Phase 2–8 和实验设计。
4. [AI 辅助开发记录](docs/ai-development-log.md) 说明第三方能力和本项目贡献。
