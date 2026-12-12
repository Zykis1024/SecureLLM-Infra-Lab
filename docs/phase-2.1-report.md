# Phase 2.1 开发与验收报告

2026-12-12 · 本机 macOS ARM64 · 仅用合成数据与 Mock

## 起点与目标

开发前 `git status` 显示工作区干净，`git branch -vv` 与 `git log --oneline -5` 显示 main 在 `67816bb`。`git remote -v` 指向 Zykis1024/SecureLLM-Infra-Lab。用 `git ls-remote --heads origin refs/heads/main refs/heads/feat/input-security` 核对远程，只有相同的 main 记录。从该提交执行 `git switch -c feat/input-security`。本阶段在模型调用前检查全部消息，交付范围止于开放 PR，人工审查与合并由项目所有者决定。

环境沿用 Python 3.12.15、uv 0.13.1、FastAPI 0.165.2、Pydantic 2.14.4、Uvicorn 0.56.0、HTTPX 0.29.0、pytest 9.2.0、AnyIO 4.16.0 和 Ruff 0.17.7。依赖清单和锁文件无变动，未引入新许可或依赖包。

## 实际变更

|操作|文件|用途|
|---|---|---|
|新增|`app/security/__init__.py`、`policies.py`、`input_guard.py`|定义包、静态规则和独立检查器|
|修改|`app/main.py`|接入输入检查、映射 403 和 503、更新 OpenAPI|
|新增|`tests/test_input_guard.py`|规则边界、优先级、消息副本和重复处理|
|修改|`tests/test_api.py`|适配器调用验证、隐私、并发、异常和 API 文档|
|新增|`docs/security.md`、`docs/phase-2.1-report.md`|规则说明和本报告|
|修改|`README.md`、`docs/architecture.md`、`docs/learning.md`、`docs/ai-development-log.md`|复现步骤、架构图、教学、贡献记录|

所有策略均使用标准库，易于本地复验。先查拒绝标记，避免已经处理的部分消息被提前交给模型。再按顺序脱敏，创建新的 Message。检查异常一律中止本次请求，返回 503，避免转发未检查内容。详见[架构决策](architecture.md)和[格式限制](security.md)。

## 自动化测试

|命令|开发前|开发后|
|---|---|---|
|`.venv/bin/python -m pytest -v`|29 passed in 0.16s，0 失败|下行使用严格警告模式|
|`.venv/bin/python -m pytest -v -W error`|未执行此组合|44 passed in 0.16s，0 失败|
|`.venv/bin/ruff check app tests`|All checks passed!|All checks passed!|
|`.venv/bin/ruff format --check app tests`|7 files already formatted|11 files already formatted|
|`uv pip check --cache-dir .uv-cache`|23 包兼容|23 包兼容|
|`uv lock --cache-dir .uv-cache --check --offline`|本次基线未运行|锁与项目一致|

保留 6 项模型单测和 23 项原 API 测试，扩充原 OpenAPI 断言。新增 11 项规则单测、4 项 API 测试。以上为一次实测，耗时不是性能基准。

|验收项|状态|证据|
|---|---|---|
|正常输入、三类字段、混合与重复匹配|已实现且测试通过|精确核对结果文本、角色、顺序、去重后的策略 ID 和原对象|
|阻止调用、补试隔离|已实现且测试通过|AsyncMock 记录拒绝时零调用，允许补试时两次都只收到已处理的完整历史|
|检查异常与日志隐私|已实现且测试通过|用替身抛出含合成文本的错误，断言 503、零模型调用、响应与 DEBUG 捕获日志不含该文本|
|回归、并发、静态与格式检查|已实现且测试通过|44 项测试及两项 Ruff 检查通过|
|真实 HTTP、Swagger、README 示例|已实现且测试通过|见下表。仅限本机现有环境|

## 真实 HTTP 与复现

在项目根目录运行以下命令，按 [README](../README.md) 在第二终端执行 curl。等待 Uvicorn 显示运行地址后再发请求。

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12 --offline
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

本机已有完整缓存，首次安装需去掉 `--offline`。使用 HTTPX 向真实回环端口发送 9 个请求并断言响应。聊天请求统一为 POST /v1/chat/completions，模型为 mock，角色为 user。下表仅摘录响应中的有效字段。

|请求路径或消息内容|HTTP|结果|
|---|---|---|
|GET /health|200|`{"status":"ok"}`|
|GET /docs|200|HTML 包含 SwaggerUIBundle|
|GET /openapi.json|200|包含 200、400、422、502、504、403、503|
|请介绍一下Docker|200|Mock: 请介绍一下Docker|
|我的测试邮箱是 demo@example.com|200|Mock: 我的测试邮箱是 [EMAIL]|
|邮箱 demo@example.com，编号 DEMO-CUSTOMER-12345|200|Mock: 邮箱 [EMAIL]，编号 [CUSTOMER_ID]|
|DEMO-PRIVATE-67890|200|Mock: [PRIVATE_ID]|
|[DEMO_BLOCK]|403|`input_policy_blocked`|
|`messages: []`|422|`invalid_request`|

另外从 Chrome 的 Swagger 页面提交「联系 demo@example.com」，返回 200 和「Mock: 联系 [EMAIL]」。用 README 的 curl 复验时，首次就绪探测早于端口监听，重试后成功，所有示例符合预期。两次临时服务均已关闭。503 仅在进程内模拟检查器异常验证。

## 局限与后续

规则仅适用于[指定合成格式](security.md)。未匹配的内容可能原样回显。测试结论仅覆盖这些样本，未测真实检出率或推理性能。Phase 2.2 规划在模型返回后验证独立的输出检查，并使用预设合成回复测试。当前未实施。
