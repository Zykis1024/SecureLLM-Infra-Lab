# Phase 2.4 工程验收报告

2026-12-12 · 本机 API Key 认证、按调用者限制请求频率、结构化审计 v2

## 基线与环境

从 feat/policy-audit 的 [e506187](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/e506187cb7407633a74033901c7dc64ee1c5c346) 创建 feat/auth-rate-limit。开发前工作区干净，远程与本地 main、输入、输出、审计分支对应 67816bb、c2836a4、4fc2eaf、e506187。直接上游为 [#3](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/3)，间接依赖 [#2](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/2) 和 [#1](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/1)。上游合并后需要复核目标和差异。

Apple M5，24 GiB，macOS 27.2.1 arm64。Python 3.12.15、uv 0.13.1、FastAPI 0.165.2、Starlette 1.10.0、Pydantic 2.14.4、HTTPX 0.29.0、Uvicorn 0.56.0、PyYAML 6.0.4、AnyIO 4.16.0、pytest 9.2.0、Ruff 0.17.7。没有新依赖或新增第三方许可，pyproject.toml 和 uv.lock 未变。

## 实现与审查

目标是在解析聊天正文前确认身份和额度，并保留既有输入、输出、Mock、错误结构、重试和审计行为。默认入口加载内容策略，再校验独立环境配置。工厂可注入隔离设置。详见[架构与决策](architecture.md)。

1. ChatContext 为每次聊天创建 UUID。单个 Bearer 头对应随机机器密钥，服务端仅保存校验摘要，遍历受限注册表验证。缺失或无效返回 401，拒绝前不读正文。逻辑身份由服务端映射，移除认证头后向下游传递请求独有状态。
2. [单进程限流](rate-limiting.md)按 client_id 使用独立队列。单调时钟下使用 (t−W,t]，短锁内清理、判断与追加。超额 429，不追加。认证和限流异常均停止并返回 503。锁外执行请求校验、输入检查、模型、输出检查。
3. 准入记一次。参数错误、内容拒绝、后端失败、超时和取消都不退款。仅可重试的生成故障可在同次准入内补试一次。JSON 请求和成功响应兼容，旧聊天客户端必须补充认证头。
4. [审计 v2](audit-logging.md)增加认证、限流决定和组件故障，可信身份随事件传播。检查敏感材料、正文、日志、响应及错误，使用受控字段。审计写失败保留原决定，不能保证日志完整。

## 变更清单

|类别|路径|
|---|---|
|新增应用与示例|.env.example、app/access/{__init__,authentication,config,rate_limiter}.py、app/factory.py|
|新增测试|tests/{identities,live_access,test_access_pipeline,test_auth_config,test_rate_limiter}.py|
|新增文档|docs/{authentication,rate-limiting,phase-2.4-report}.md|
|修改应用|app/main.py、app/observability/{audit,request_context}.py|
|修改测试|tests/{fixed_replies,live_audit,test_api,test_audit,test_policy_config,test_policy_integration,test_security_pipeline}.py|
|修改文档|README.md、docs/{ai-development-log,architecture,audit-logging,learning,policy-configuration,roadmap,security}.md|
|合计|新增 14，修改 18，删除 0|

## 自动化与复现

在项目根目录按 [README](../README.md) 运行。pytest 以 -W error 执行，耗时仅对应测试运行，不代表服务性能。

|检查|实测|
|---|---|
|开发前|150 通过，0.77 秒，Ruff 24 个文件，原 HTTP 验收 35 次聊天、83 条 v1 事件|
|本阶段|新增 88 项，认证配置 43、窗口 12、访问链路 33。238 通过，失败 0，跳过 0，1.59 秒|
|Ruff|check 和 format --check 通过，34 个文件|
|依赖|uv pip check 通过，24 个已安装包。uv lock --check --offline 通过，解析 26 项|
|独立临时虚拟环境|指定 UV_PROJECT_ENVIRONMENT，使用本地缓存执行 uv sync --offline --locked --no-build，再运行 pytest，238 通过，2.30 秒。复用解释器与缓存，未验证全新主机联网安装|
|启动失败|独立 Uvicorn 子进程验证缺失、空表、无效注册表和错误额度配置均终止且错误输出无凭据|
|故障注入|认证或限流异常为 503，未调用模型。覆盖审计失败、传输中断、取消与下一请求继续处理、模型错误与内部重试|

开发中将启动入口与应用工厂分开，解决默认导入依赖本机注册表的问题。迁移历史测试到随机合成身份。修正 Ruff 导入顺序与 UP031 提示。窗口边界比较采用队首加 W，覆盖 0.1 到 10.1 秒的精确到期。取消后验证后续请求余额与独立请求 ID。

## 回环 TCP 实测

以下两套脚本使用隔离子进程与 HTTPX。端口为本次观测值，重跑会变化。只统计聊天请求，健康检查和文档访问不计入。

|入口|端口及观测|请求 ID 数|事件数|
|---|---|---:|---:|
|tests.live_audit|63512，默认内容策略、正常回复、输入处理、400、422 与并发|29|124|
|同上|63520、63523，固定模型输出脱敏 200 和输出拒绝 403|3|15|
|同上|63525、63529，分别改变输入、输出策略并拒绝|2|9|
|同上|63535，错误策略启动失败。63538，恢复默认配置|1|5|
|tests.live_access|63543，身份、扣减、超额和隔离|6|25|
|同上|63546，合成无效身份 401，未认证错误 JSON 401，认证后错误 JSON 400，输入脱敏 200、拒绝 403、正常 200，耗尽后错误 JSON 429|7|24|
|同上|63551，真实等待与恢复|3|13|
|同上|63561，单身份并发|12|46|
|同上|63570，双身份并发|10|42|
|两套脚本合计|35 + 38 次聊天，153 + 150 条 v2 事件，输出流隐私断言通过|73|303|

### 额度消耗与恢复

63543 的窗口为 10 秒，额度为 3。下表为本次响应头读数。

|请求|HTTP|Remaining|Retry-After 秒|
|---|---:|---:|---:|
|未认证|401|无|无|
|client-a 第 1 次|200|2|无|
|client-a 第 2 次|200|1|无|
|client-a 第 3 次|200|0|无|
|client-a 第 4 次|429|0|10|
|client-b 第 1 次|200|2|无|

63551 的独立实例为 2 秒 1 次。第一次 200，第二次 429 提示等待 2 秒，实际等待 2.103 秒后第三次 200。单独复跑 README 临时示例得到 200、剩余 2、五条事件，未计入上表。

### 并发与可观测证据

|真实 HTTP 批次|200|429|唯一请求 ID|事件|进程内同参数模型调用|
|---|---:|---:|---:|---:|---:|
|A 同时提交 12 个，额度 5|5|7|12|46|5|
|A、B 各 5 个，各限 3|各 3|各 2|10|42|共 6|

两次均未超额。HTTP 脚本使用线程池按请求 ID 核对每组事件，成功组包含 INPUT 和 OUTPUT，拒绝组没有内容事件。最后一列来自独立的 ASGI 测试，用 asyncio.Barrier 和 AsyncMock.await_count 核对，真实 HTTP 脚本没有直接计量模型调用。

### 文档、浏览器与审计实例

GET /health 公开返回 200。HTTPX 检查 /docs、/openapi.json，进程内测试核对 Bearer、错误定义与响应头。Chrome 在 8000 端口实际打开 Swagger，查看 Authorize、BearerAuth 和响应说明，匿名执行聊天得到 401 invalid_api_key、WWW-Authenticate 为 Bearer，请求 ID 为 2242010e-f368-474f-bf38-1ea8caf30276。为避免浏览器操作记录保存凭据，未输入密钥。已认证、脱敏与限流走真实 HTTPX。

[实际事件 JSON Lines](audit-logging.md)中，6fc08fd9-3121-4ae7-8086-21e3f76ed94e 为 client-a 认证成功、准入余额 2、输入和输出 ALLOW、200 SUCCESS。c92d520c-9480-4854-9d1d-a0158ba11726 无可信身份，401 UNAUTHENTICATED。b42f5687-df50-4147-9bc0-2ff0317c2e0d 为 client-a 余额 0、等待 10 秒、429 RATE_LIMITED。

## 范围与下一步

本机单进程、非流式 Mock 已验证。重启重置窗口，暂无共享额度、生产密钥托管、细粒度授权、持久审计或真实推理。未验证多 Worker、Kubernetes、生产负载或真实模型。下一阶段可利用现有输入输出检查点、策略快照、准入与故障审计评估 NeMo Guardrails 兼容性。尚未安装或启动相关工作。

## GitHub 交付记录

[私有仓库](https://github.com/Zykis1024/SecureLLM-Infra-Lab) · [feat/auth-rate-limit](https://github.com/Zykis1024/SecureLLM-Infra-Lab/tree/feat/auth-rate-limit) · [PR #4](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/4) · [全部提交](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/4/commits)

创建时已核对作者及仓库所有者均为 Zykis1024。PR 开放，来源 feat/auth-rate-limit，目标 feat/policy-audit，涉及 32 个文件。未合并、未发布。创建时的三次提交如下。

- [67b2bfd](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/67b2bfd24501284bf7601a89bb47b0c84032299d) 认证配置、身份验证和精确滑动窗口。
- [0a9b19f](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/0a9b19f0bb1896a6f890ee43651360d0eef1a6d0) 聊天准入、审计、OpenAPI 和测试。
- [3d652c9](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/3d652c92dbbde614042a4788ce2555b895d860bc) 技术文档和验收证据。

首次推送后，本地与远程指向 3d652c9，四条上游分支保持原值。创建 PR 后补录本节与路线图，交付记录提交可在[提交列表](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/4/commits)中查看。
