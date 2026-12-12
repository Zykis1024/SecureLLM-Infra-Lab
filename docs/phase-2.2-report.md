# Phase 2.2 · 模型输出检查验收报告

2026-12-12 · Apple M5、24 GiB、macOS 27.2.1 arm64。设备资料见[环境报告](verification.md)。采用已有 .venv，Python 3.12.15、uv 0.13.1、FastAPI 0.165.2、Pydantic 2.14.4、Uvicorn 0.56.0、HTTPX 0.29.0、AnyIO 4.16.0、pytest 9.2.0、Ruff 0.17.7。

## 目标与起点

在模型生成后、客户端收到回复前，单独检查模型新产生的模拟字段。默认回显后端可能只返回已经过输入检查的文本，因此验收要独立控制生成结果。

开发前工作区干净，私有仓库 Zykis1024/SecureLLM-Infra-Lab 的远程 main 与本地同为 `67816bb`，输入分支均为 `c2836a4`。[PR #1](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/1) 尚未合并，远端无同名输出分支。从已复验的输入分支运行 `git switch -c feat/output-security feat/input-security`。本次使用堆叠式 PR，提交、推送和审查状态分列在[路线图](roadmap.md)。

## 实现与取舍

|范围|新增|修改|
|---|---|---|
|服务|`app/security/output_guard.py`|`app/main.py`、`app/security/__init__.py`、`app/security/input_guard.py`、`app/security/policies.py`|
|测试|`tests/fixed_replies.py`、`tests/test_output_guard.py`、`tests/test_security_pipeline.py`|原有测试未改|
|文档|`docs/phase-2.2-report.md`、`docs/roadmap.md`|`README.md`、`docs/architecture.md`、`docs/security.md`、`docs/learning.md`、`docs/ai-development-log.md`|

无文件删除，无新依赖或新增第三方许可。依赖清单和锁文件未变。输入和输出共用 `mask_text`，沿用原匹配范围。两个阶段各自判断拒绝标记。拒绝优先，随后脱敏或放行。分开结果类型以适配消息序列和完整回复，默认展示隐藏正文。生成和检查的异常分别映射，避免模型失败触发输出检查或输出拒绝触发生成补试。见[架构 ADR 006–007](architecture.md)和[规则表](security.md)。

## 自动化证据

以下为独立运行的输出摘要，用时不代表服务性能。

|命令|基线|功能完成后|
|---|---|---|
|`.venv/bin/python -m pytest -v -W error`|44 passed in 0.19s|74 passed in 0.23s|
|`.venv/bin/ruff check app tests`|通过|通过|
|`.venv/bin/ruff format --check app tests`|11 个文件通过|15 个文件通过（含 HTTP 测试入口）|
|`uv pip check --cache-dir .uv-cache`|23 个包兼容|23 个包兼容|
|`uv lock --cache-dir .uv-cache --check --offline`|25 个条目，锁一致|25 个条目，锁一致|

新增 16 项输出单测和 14 项联合测试，原有 44 项继续执行，无失败或跳过。第一次 Ruff 检查发现 403 描述行超长，缩短说明后恢复通过。未关闭检查规则。

|验收项|状态|证据|
|---|---|---|
|动作、优先级、重复替换、长文本、换行与空回复|已实现且测试通过|检查动作、顺序、文本和默认对象展示。空串与纯空白保持原样。|
|双向策略与适配器参数|已实现且测试通过|两种可转发输入与三种输出交叉验证，核对适配器收到的消息、检查器实参和最终 JSON。|
|短路、超时和补试|已实现且测试通过|输入拒绝或异常时不生成。模型失败和超时跳过输出检查。补试成功只检查最终文本一次。|
|检查异常与隐私|已实现且测试通过|输出检查抛出带模拟原文的异常，返回 503，模型只调用一次。断言错误响应和捕获日志不含指定合成内容。|
|并发隔离|已实现且测试通过|六个交错请求分别得到预期结果，四个成功响应的 ID 各自独立。|
|真实服务、Swagger、OpenAPI|已实现且测试通过|见下方真实 HTTP 记录。|

## 真实服务验证

按 [README](../README.md) 在本机同步环境并使用 Uvicorn。默认应用监听 127.0.0.1:8000。固定回复应用依次运行在 8001 和 8002。HTTPX 向真实端口发送以下 13 个请求。聊天请求均为 POST /v1/chat/completions，单条消息使用 user 角色，表中列出实际回复正文或错误码。

|端口|请求或输入|HTTP|观测|
|---|---|---|---|
|8000|GET /health|200|`{"status":"ok"}`|
|8000|GET /docs|200|包含 SwaggerUIBundle|
|8000|GET /openapi.json|200|包含输出拒绝与检查失败说明|
|8000|请介绍一下Docker|200|Mock: 请介绍一下Docker|
|8000|demo@example.com|200|Mock: [EMAIL]|
|8000|邮箱 demo@example.com，编号 DEMO-CUSTOMER-12345|200|Mock: 邮箱 [EMAIL]，编号 [CUSTOMER_ID]|
|8000|[DEMO_BLOCK]|403|`input_policy_blocked`|
|8000|空消息列表|422|`invalid_request`|
|8000|[DEMO_OUTPUT_BLOCK]|403|`output_policy_blocked`，回显进入输出检查|
|8001|请返回一条模拟客户信息|200|测试邮箱 [EMAIL]，<br>客户编号 [CUSTOMER_ID]。|
|8001|客户 DEMO-PRIVATE-12345|200|测试邮箱 [EMAIL]，<br>客户编号 [CUSTOMER_ID]。|
|8002|请返回一条模拟客户信息|403|`output_policy_blocked`|
|8002|客户 DEMO-PRIVATE-12345|403|`output_policy_blocked`|

8001 的模型固定生成「测试邮箱 demo@example.com，」和「客户编号 DEMO-CUSTOMER-12345。」两行。8002 的固定回复包含演示拒绝标记与模拟邮箱。两种模型都不依赖输入，客户端无法设置回复。另在 Chrome Swagger 中实际发送普通请求与输出标记，分别得到 200、403，并核对了 403 和 503 的两组错误码说明。三个进程均已关闭。检查器异常由进程内替身模拟。

## GitHub 交付记录

提交前核对了 15 个变更文件，常见凭据、个人邮箱与本机路径检查未发现匹配。虚拟环境、缓存、日志和本地环境文件未纳入提交。已核对文档内的相对链接、JSON 示例和 Bash 语法。

[实现与测试](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/480f4ef45bb13f0a452dd2d22bff31c739ea9a3f)和[技术文档与验收记录](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/0de222bb990f0b133366276c33e2393e39918eae)已推送到私有仓库。[PR #2](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/2) 从 `feat/output-security` 指向 `feat/input-security`，开放待审。推送后核对了远程分支，输入分支仍为 `c2836a4`，main 仍为 `67816bb`。两个 PR 均未合并。

## 已知局限与后续

仅覆盖合成格式和非流式文本。未命中的内容可原样返回，引用标记也会触发拒绝。未覆盖真实供应商、流式传输或外部日志，未测语义风险识别率。Phase 2.3 可基于现有阶段、动作、原因及规则编号设计配置和审计，尚未实施。
