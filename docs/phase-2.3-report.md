# Phase 2.3 · 安全策略与结构化审计验收

2026-12-12 · Apple M5，24 GiB，macOS 27.2.1 arm64。Python 3.12.15，uv 0.13.1，FastAPI 0.165.2，Pydantic 2.14.4，Uvicorn 0.56.0，HTTPX 0.29.0，AnyIO 4.16.0，pytest 9.2.0，Ruff 0.17.7。

## 目标、起点和设计

让两个阶段可独立配置，用同一服务端 ID 关联请求与实际执行的决策，不记录业务正文。工作区初始干净。私有仓库 main 为 `67816bb`，输入分支为 `c2836a4`，输出分支为 `4fc2eaf`，本地与远程相符。[PR #1](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/1) 和 [PR #2](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/2) 均开放。从 `feat/output-security` 创建 `feat/policy-audit`，直接依赖 #2，间接依赖 #1。

|范围|新增|修改|
|---|---|---|
|策略|`config/security.yaml`、`app/security/policy_config.py`、`policy_loader.py`|`app/security/` 中的 `policies.py`、`input_guard.py`、`output_guard.py`|
|网关|`app/observability/` 下的 `__init__.py`、`audit.py`、`request_context.py`|`app/main.py`|
|测试|`tests/` 下的 `test_policy_config.py`、`test_policy_integration.py`、`test_audit.py`、`live_audit.py`|`tests/test_api.py`、`tests/test_security_pipeline.py`|
|文档|`docs/` 下的 `policy-configuration.md`、`audit-logging.md`、`phase-2.3-report.md`|README、架构、安全、学习、AI 开发记录、路线图|
|工程|无|`.gitignore`、`pyproject.toml`、`uv.lock`|

新增 13 个文件，修改 15 个，无删除。唯一新增依赖为 PyYAML 6.0.4。安装元数据声明 MIT、Python ≥3.10。使用 PyPI 的 CPython 3.12 macOS arm64 wheel，uv.lock 包含 SHA-256。包解析最初受网络限制，随后使用授权网络安装，未升级其他包。

- [配置 Schema](policy-configuration.md) v1 分离输入和输出，支持阶段标记、邮箱和两类编号。代码注册匹配器。默认策略 1.0.0 与 2.2 一致。应用创建时校验并编译，拒绝先于替换。
- [请求与审计](audit-logging.md)记录真实事件原文。ASGI 中间件生成 UUID v4，关联 X-Request-ID 和日志。检查失败时阻断，写日志失败时保留安全决策。决策依据见[架构 ADR 008–012](architecture.md)。

## 可复现检查

|检查|基线|本阶段一次实测|
|---|---|---|
|`.venv/bin/python -m pytest -v -W error`|74 通过，0.22 秒|150 通过，0.64 秒，失败 0，跳过 0|
|Ruff check / format --check|通过，15 文件格式正确|通过，24 文件格式正确|
|uv pip check|23 包兼容|24 包兼容|
|uv lock --check --offline|25 项一致|26 项一致|
|临时独立环境|本轮未重建基线|离线锁定安装 24 包，150 通过，1.38 秒|

新增 40 项配置、9 项策略集成、27 项审计测试。保留原有 74 项，调整测试替身参数并断言输出快照。执行命令见 [README](../README.md)。临时环境通过 UV_PROJECT_ENVIRONMENT 指向独立目录，执行 `uv sync --locked --offline --no-build --cache-dir .uv-cache`，随后由临时 Python 运行 pytest。时间只代表该次测试运行。

检查异常、模型异常与超时、有限补试、响应开始前内部异常、任务取消、传输中断和审计编码或写入故障均由自动化测试模拟。混合并发测试让六个生成调用同步交错，另有两个提前结束的请求。检查实际事件集合、顺序、分组、模型调用次数和内容边界。

## 真实 HTTP 和日志

`.venv/bin/python -m tests.live_audit` 启动独立本机 Uvicorn 进程。HTTPX 校验 /health、/docs、/openapi.json 和 POST /v1/chat/completions。以下记录为一次真实运行，端口由系统临时分配。

|127.0.0.1 端口|版本与场景|结果|聊天请求 / 事件|
|---|---|---|---|
|60732|1.0.0，默认服务|9 次顺序请求及 20 次混合并发均符合预期|29 / 66|
|60743|1.0.0，模型独立生成邮箱和客户编号|普通输入和已脱敏输入均返回 200，输出含 [EMAIL]、[CUSTOMER_ID]|2 / 6|
|60745|1.0.0，固定模型生成输出拒绝标记|403 output_policy_blocked|1 / 3|
|60748|1.0.1，仅把输入邮箱动作改为 BLOCK|同一邮箱从 200 MASK 变为 403 input_policy_blocked|1 / 2|
|60750|1.0.2，仅把输出邮箱动作改为 BLOCK|同一普通请求与同一模型回复从 200 MASK 变为 403 output_policy_blocked|1 / 3|
|60752|临时无效动作，套接字仅预留|子进程非零退出，policy_schema_invalid，未完成启动|0 / 0|
|60753|再次启动默认服务 1.0.0|200，Mock: [EMAIL]|1 / 3|

默认服务顺序请求覆盖普通聊天、单邮箱、三字段联合脱敏、输入拒绝、输出拒绝、非法 JSON、空消息、缺失字段、未知字段。20 次混合并发由普通、邮箱、输入拒绝、输出拒绝和空消息组成，各 4 次。成功、拒绝、格式错误、字段错误分别核对 200、403、400、422。

共 35 次真实聊天请求，83 条审计事件。逐进程按 ID 核对状态、动作、版本和完成事件。stdout、stderr 未匹配指定的模拟原文、客户端 ID、查询参数、异常配置标记或测试头值。临时服务和文件已清理。

### Chrome Swagger UI

8000 端口加载健康和聊天接口，显示请求 ID 响应头与 403、503 说明。另实际发送三次请求，产生八条事件。

|操作|HTTP 和结果|X-Request-ID|完成耗时|
|---|---|---|---|
|普通聊天|200 Mock: 请介绍一下Docker|`89ca146b-569d-4886-9651-c17b5a05d3b2`|3.656 ms|
|邮箱脱敏|200 Mock: 测试邮箱 [EMAIL]|`2ff9e590-4029-4caa-b89e-559fe24ffabb`|0.857 ms|
|输入拒绝|403 input_policy_blocked|`6ae1f4df-5d9e-4b26-a9f3-4d2c77a13615`|0.475 ms|

邮箱请求的三条实际事件见[审计示例](audit-logging.md)。耗时为服务端单次观测，不代表性能基准。验收后已停止 8000 服务。

## 修复和边界

- Ruff 报告导入顺序、行长和 zip 缺少明确长度约束。调整格式和严格配对后通过。
- 传输失败测试最初缺少 application/json 类型头，实际走到请求校验。补齐后确认仅发送一次响应头，断开时没有生成成功完成事件。
- 只覆盖本地合成规则、Mock 和非流式请求。没有外部日志、生产持久化、语义效果或正式性能验证。策略切换依赖新实例，版本需人为维护。同步输出可能阻塞或丢事件。下一阶段可复用请求上下文和结构化事件加入身份认证与限流，当前尚未实施。

## GitHub 交付

私有仓库 [Zykis1024/SecureLLM-Infra-Lab](https://github.com/Zykis1024/SecureLLM-Infra-Lab) 中，Zykis1024 已创建 [PR #3](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/3)，由 [feat/policy-audit](https://github.com/Zykis1024/SecureLLM-Infra-Lab/tree/feat/policy-audit) 指向 `feat/output-security`，开放待审。推送后核对 main、输入和输出分支，均保持基线。无 PR 合并，未发布。

|已推送的实现及验收提交|范围|
|---|---|
|[431d6ef](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/431d6efe35971e7da83dea197e5f21dff161b673)|策略加载、校验、编译及双向规则|
|[1f3b57a](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/1f3b57a667b08a97162553677078dc628db2cbaf)|请求关联、审计、接口集成和测试|
|[0fb87d0](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/0fb87d08568de83010b08a74fafa6d9811112cb1)|架构、手册、学习资料和验证记录|

创建 PR 后补录本节和[路线图](roadmap.md)。提交前检查了全部 28 个文件，常见凭据和个人路径模式未命中，相对链接、JSON、JSON Lines、YAML 和 Bash 示例检查通过，配置手册的临时策略示例实际输出 `1.0.0 MASK` 与 `1.0.1 BLOCK`。
