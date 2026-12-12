# Phase 2.5 · NeMo Guardrails 集成与兼容性验收

2026-12-12 · 已实现且测试通过，范围限本机 CPU、确定性正则、非流式 Mock。

## 基线与目标

从 [feat/auth-rate-limit 的 afdb94e](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/afdb94eee2eac6c51dff2b491bd98eaf68c6b392) 新建 feat/nemo-guardrails。开发前工作区干净，远端五条分支均与本地一致。直接依赖开放的 [#4](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/4)，依次依赖 [#3](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/3)、[#2](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/2)、[#1](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/1)。上游合并后复核目标和差异。

目标是在保留原生网关、访问控制、模型生成和错误契约的情况下，验证一个能独立启用的输入、输出检查框架。开发设备 Apple M5，24 GiB，macOS 27.2.1 arm64，Python 3.12.15、uv 0.13.1，FastAPI 0.165.2、Pydantic 2.14.4、Uvicorn 0.56.0、HTTPX 0.29.0、PyYAML 6.0.4、pytest 9.2.0、Ruff 0.17.7。

## 选型与实现

根据 [NVIDIA 官方接口](https://docs.nvidia.com/nemo/guardrails/latest/run-guardrailed-inference/using-python-apis/check-messages)和 [PyPI 发行包](https://pypi.org/project/nemoguardrails/0.25.0/)，在独立虚拟环境验证 nemoguardrails 0.25.0，增加一个可选依赖。安装 wheel 后检查实际签名与引擎类型。默认环境未装 NeMo，保留 24 包。增强环境 71 包，原有版本无变化。锁文件 74 项。许可、离线边界和测量方法见[兼容性记录](nemo-compatibility.md)。

- [架构](architecture.md)沿用请求 ID、认证、限流、参数校验顺序。原生模式不导入 SDK。混合模式每个方向先执行原生检查。NeMo 接受处理后的副本，不能恢复脱敏内容。一次准入只扣一次，模型补试不重新执行输入或重复检查最终输出。
- [适配器](../app/security/nemo.py)在启动前限制配置结构、转义标记，以 RailsConfig 和 Guardrails 强制 IORails。lifespan 管理启动关闭。模型数组为空。检查指定 RailType，直接验证真实结果 passed、blocked 和规则名 regex check input、regex check output。替换临时配置两个标记后，旧实例与新实例在相同输入、输出上分别表现为拒绝和通过，反向样本结果也交换。
- 多轮对话保留角色和顺序。内置输入正则只看最后一条 user。原生规则仍检查全部角色。输出传入本次完整 assistant 回复。未知结果、改写或异常返回 503，规则拒绝 403。保留 ChatResponse、认证挑战、请求 ID、余额和重试头。
- 内容检查前的 401、429、400、422 不进入引擎。检查超时用协程预算。单元测试注入异常、取消和模型补试，验证后续请求、额度和调用次数。并发专项验证同实例十次请求、两身份各五次、十次模型调用、二十次 SDK 调用及独立 ID。还验证取消、拒绝与成功混合请求。
- [审计](audit-logging.md)原生维持 v2，混合使用 v3，按引擎和阶段区分。关闭使用统计。仅输出固定 SDK 告警。动态合成凭据不入库。测试核对日志、响应和隐私标记。

## 变更文件

|类别|文件|
|---|---|
|新增应用与配置|app/security/{nemo,pipeline}.py，config/nemo/markers.yaml|
|新增测试|tests/{test_guardrails,live_nemo}.py，integration/test_nemo.py|
|新增文档|docs/{nemo-guardrails,security-engine,nemo-compatibility,phase-2.5-report}.md|
|修改应用|app/factory.py，app/observability/{audit,request_context}.py|
|修改工程配置|.env.example、.gitignore、pyproject.toml、uv.lock|
|修改原有测试|tests/{live_audit,test_access_pipeline,test_api,test_audit,test_security_pipeline}.py|
|修改文档|README.md、docs/{ai-development-log,architecture,audit-logging,learning,policy-configuration,roadmap,security}.md|

新增 10，修改 20，删除 0。历史测试的检查器观察位置随函数调用点迁移。复用既有服务启动工具，并支持指定测试服务模块。

## 测试证据

采用 pytest -W error，除定点处理 SDK 自身的弃用警告外未放宽警告策略。以下为一次完整复验，各行存在重复覆盖，不能相加。

|入口|通过|失败 / 跳过|用时|
|---|---:|---:|---:|
|原生开发前|238|0 / 0|1.76 s|
|默认 tests|284|0 / 0|2.44 s|
|增强 tests integration|301|0 / 0|2.80 s|
|增强 integration -m nemo|17|0 / 0|0.72 s|
|临时默认环境|284|0 / 0|3.24 s|
|临时增强环境|301|0 / 0|5.50 s|

原 238 项保留，新增 46 项网关与配置测试、17 项增强专项。专项包含实际引擎执行、受控错误结果替身及日志检查。未安装 SDK 时显式执行专项会失败。Ruff check 与 format --check 通过，39 个文件。两套环境 pip check 和离线锁文件检查通过。独立空环境用本机缓存同步后复现。

## 真实 HTTP 验收

按 [README](../README.md) 执行。原有 live_audit 和 live_access 在两个环境都以原生模式分别复验，每套共 73 次聊天、303 条事件。健康、策略更改、400、422、认证、限流、等待恢复与隐私检查通过。另用 tests.live_nemo 在增强环境启动真实 Uvicorn 子进程。

|模式 / 本次端口|聊天|200|401|403|429|503|事件|模型调用|SDK 检查|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|native / 50158|16|10|2|2|2|0|69|11|0|
|hybrid / 50165|16|8|2|4|2|0|88|10|20|
|故障注入 / 50173|1|0|0|0|0|1|5|0|1 次注入|

最后一行测试故障响应，未实际执行该次 SDK 规则。其余混合请求通过保留真实执行的包装器统计调用，模型独立计数，退出时核对。两种模式各有一批 7 个并发请求，均为 5 个 200、1 个 401、1 个 429，逐请求验证身份、唯一 ID、响应与事件。429 有正整数 Retry-After。临时服务、计数和日志目录随测试关闭清理。

|同一合成用例|native|hybrid|hybrid 的 NeMo 阶段|
|---|---|---|---|
|普通|200|200|输入与输出|
|模拟邮箱输入|200 脱敏|200 脱敏|输入与输出|
|原生输入标记|403|403|无|
|NeMo 输入标记|200|403|输入拒绝|
|模型独立产生邮箱|200 脱敏|200 脱敏|输入与输出|
|模型独立产生 NeMo 输出标记|200|403|输出拒绝|
|模型独立产生原生输出标记|403|403|仅输入|
|匿名 / 超额|401 / 429|401 / 429|无|

真实事件及请求 ID 见[审计手册](audit-logging.md)。Chrome 在 49922 端口实际验证健康检查、Swagger Authorize、OpenAPI Bearer 与错误定义、匿名 401 及请求 ID。凭据未输入浏览器。成功、脱敏与限流通过真实 HTTPX 请求验证。临时浏览器服务已关闭。

## 成本、问题和边界

测试后默认与增强目录分别为 52 和 224 MiB。独立进程单次观察 SDK 导入 173.667 ms，构造与启动 14.638 ms，输入与输出检查分别 0.430 和 0.093 ms。未测峰值内存。未开展正式性能或安全效果实验。

实际遇到离线锁解析缺元数据、SDK 默认配置弃用警告、原生策略 ID 误触隐私断言、子日志器告警传播问题。处理与复验证据见[兼容性报告](nemo-compatibility.md)。启动与检查的异步预算不强制中断同步代码。运行时网络检查仅覆盖选定 Python 审计事件。未验证真实模型、语义判断、流式回复、跨进程额度和生产部署。

现有双模式、固定输出后端、显式检查结果和配置版本可供 Phase 2.6 在受控样本上比较误报、漏报和脱敏正确性。尚未建立正式数据集或计算上述指标。

## GitHub 交付

[私有仓库](https://github.com/Zykis1024/SecureLLM-Infra-Lab) · [功能分支](https://github.com/Zykis1024/SecureLLM-Infra-Lab/tree/feat/nemo-guardrails) · [PR #5](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/5) · [全部提交记录](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/5/commits)

仓库所有者与 PR 作者均为 Zykis1024。来源 feat/nemo-guardrails，目标 feat/auth-rate-limit。PR 创建时已核实开放状态，涉及 30 个文件，未合并或发布。

- [46dfea1](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/46dfea188f2adc6e226e08e54ff13b8a55528e8c) 可选依赖、受控配置和 SDK 适配器。
- [2aaaee2](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/2aaaee24c7374f9b21b575ecdd8e8891964b239f) 双模式检查、审计与网关测试。
- [245def7](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/245def7e039dfb7e1b3c6c862fceadc36b79fe59) IORails 专项和真实 HTTP 对照。
- [a2cba01](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/a2cba015f86b2de7418e4616ab04a0aef4725632) 技术文档、学习资料和验收结果。

创建 PR 后另行提交本节与路线图中的实际链接，最终交付提交见上方完整列表。
