# 技术选型与实施计划

2026-12-12 · Phase 2.3 · 当前架构与历次决策

## 本次边界

在 Apple Silicon 上跑通从 HTTP 请求到确定性回复的完整路径。验收分别用适配器单测、进程内 API 测试和真实回环端口请求。环境见[基线报告](verification.md)，输入规则见[Phase 2.1 报告](phase-2.1-report.md)。

```mermaid
flowchart LR
  C[本机客户端] --> U[Uvicorn] --> F[FastAPI 路由]
  F --> H[健康检查]
  F --> X[生成请求 ID] --> V[Pydantic 请求校验] --> G[检查所有消息]
  G -->|ALLOW 或 MASK| B[超时与有限重试] --> A[模型接口] --> M[Mock]
  G -->|BLOCK 403 或检查异常 503| E[结构化错误]
  M --> O[输出检查]
  O -->|ALLOW 或 MASK| R[ChatResponse 序列化] --> C
  O -->|BLOCK 403 或检查异常 503| E
  V -->|非法请求| E
  B -->|失败或超时| E
  E --> C
  P[不可变策略快照] --> G & O
  G & O -.决策.-> L[JSON 审计]
  X -.关联响应及完成事件.-> L
```

目标链路中，网关负责身份、权限、限流与超时，输入策略决定放行、拒绝或脱敏。模型层根据配置选择后端，输出策略复查模型结果。审计只采集必要元数据，如请求 ID、策略 ID、结果、延迟，监控使用低基数标签。策略、后端与部署独立演进。当前仅支持本机非流式合成输入和输出规则，已有逐请求审计，尚无鉴权、限流和持久化。

## Phase 2.1 · 从校验到适配器

1. `schemas.py` 先校验结构。失败时按原有契约返回 400 或 422。
2. `security/policies.py` 定义动作和静态规则。`security/input_guard.py` 只接收已校验的消息序列，返回动作、原因、策略编号和新的消息序列。规则不依赖 FastAPI 或特定模型。
3. `main.py` 将拒绝和检查异常分别映射到 403、503。其余请求只将 `processed_messages` 交给 `complete_with_timeout`，补试继续使用同一份处理结果。
4. `adapters.py` 仍只负责模型调用。后续若评估 NeMo，可沿用输入检查的结果约定，并独立验证异常行为和延迟。输出检查位于模型返回和响应封装之间。NeMo 尚未安装。

**ADR 005 · 先判拒绝，再处理可放行文本**。扫描整段对话，遇到拒绝标记立刻停止，不留部分结果。校验、输入检查和后端异常各有独立响应，便于区分失败位置。详见[规则说明](security.md)。

## Phase 2.2 · 从模型回复到客户端

**ADR 006 · 将输出策略放在重试之外**。即使输入没有邮箱，模型也可能生成新的合成地址。网关仅把最后一次成功生成的完整文本交给 `check_output`，先检查再构造 Reply。输入失败或模型失败时跳过输出检查。检查异常返回 503 并丢弃回复，策略拒绝返回 403。两者都不是生成阶段的暂时故障，重试会造成额外调用。

**ADR 007 · 共享规则，分开处理两个阶段**。两个检查器分别接收消息序列和单条回复，在 [policies.py](../app/security/policies.py) 复用 `mask_text`。输入和输出的拒绝标记、结果类型、原因码各自独立。适配器只履行生成文本的约定，替换后端不必复制策略。未来评估 NeMo 时可在同一边界独立比较策略结果、异常行为与开销。详见[本阶段验证](phase-2.2-report.md)。

## 为什么这样选

- **ADR 001 · 原生 Python 3.12**。用已安装的 ARM64 解释器，限定 3.12 小版本系列，避开系统 3.9。用 [uv 锁定并同步](https://docs.astral.sh/uv/concepts/projects/sync/)运行和开发依赖，优先用 PyPI 稳定版 wheel，锁文件记录版本和哈希。若无匹配 wheel，先检查解释器与平台，再评估版本，避免隐式编译。
- **ADR 002 · HTTP 与模型解耦**。Uvicorn 提供 ASGI 服务。[Pydantic](https://docs.pydantic.dev/latest/concepts/models/) 校验嵌套消息。[FastAPI 异常处理](https://fastapi.tiangolo.com/tutorial/handling-errors/)统一错误并省略原始输入。模型只接收消息并返回文本，网关构造 HTTP 响应。仅支持非流式文本子集，不估算 token。用 Ruff 检查规范。
- **ADR 002a · 异步集成测试**。本机 Starlette 1.10.0 对同步 TestClient 搭配 HTTPX 发出弃用警告。按 [FastAPI 异步测试指南](https://fastapi.tiangolo.com/advanced/async-tests/)使用 HTTPX AsyncClient 和 ASGITransport，配合 [AnyIO 的 pytest 插件](https://anyio.readthedocs.io/en/stable/testing.html)选 asyncio。保留警告即失败的检查。应用没有启动资源，若添加 lifespan 需另管测试生命周期。
- **ADR 003 · 故障边界**。异步调用每次预算 2 秒，仅对适配器明确标记可安全重试的暂时失败补试一次。超时和其他异常直接失败，防止重复生成。这个初始值仅用于本地演示。异步超时需要后端配合取消，阻塞推理以后应独立运行。接入外部服务时再按实测设置连接、读取、总时限与幂等约束。
- **ADR 004 · 策略可选**。[NeMo Guardrails 0.25.0](https://pypi.org/project/nemoguardrails/0.25.0/) 为候选。[安装指南](https://docs.nvidia.com/nemo/guardrails/latest/get-started/installation-guide)列出 macOS、CPU 和 Python 3.11–3.13。[Python 接口](https://docs.nvidia.com/nemo/guardrails/run-guardrailed-inference/using-python-apis/overview)优先评估 Guardrails 与 RailsConfig，旧 LLMRails 已弃用。先在独立环境验证依赖、无外部调用的输入和输出规则及失败行为。发生冲突时保留独立规则与 Mock 基线，不以模型判断替代权限检查。

## 分阶段待办与验收条件

每阶段都记录需求与设计、实现差异、自动测试、手工复核、学习练习及遗留问题。以下均为规划中。

|阶段|任务|验收证据与备选方案|
|---|---|---|
|2 安全网关|已实现外部配置、双向检查和结构化审计。后续评估 NeMo。另做身份校验、限流。云端适配器默认关闭，密钥只从环境读取。|每条用例断言处理动作、策略 ID、返回内容与日志隐私。云接口先用本地替身，付费调用另行确认。|
|3 容器|经授权准备 [Docker Desktop Apple Silicon](https://docs.docker.com/desktop/setup/install/mac-install/)，核对许可、系统支持、Compose 和 ARM64 运行。构建最小镜像，设置健康检查和本机端口映射。|空环境 Compose 启动、检查日志、请求、停止。失败时记录镜像架构和容器状态，保留原生启动路径。|
|4 CI/CD|PR 上执行格式、静态检查、单测、集成、依赖检查和镜像构建，验证 ARM64，归档产物。|保留成功与故意失败的运行证据，失败阻止交付。仅交付构建产物，不自动部署公网。|
|5 本地集群|用 [kind](https://kind.sigs.k8s.io/docs/user/quick-start/) 部署单节点 Mock，配置 Deployment、Service、ConfigMap、Secret 示例、两类探针和资源限制。|记录访问、副本恢复、滚动更新和清理。官方所述 VM 至少 6 GB、建议 8 GB 针对构建 Kubernetes 等场景，实际按负载调整。|
|6 监控与评估|Prometheus 采集计数、延迟直方图、错误、策略命中与资源指标，Grafana 查看真实流量。|保存脚本、原始样本、版本、图表和失败记录，完成实验 A、B 可执行组。|
|7 本地推理|先评估 Ollama，再评估 [vLLM-Metal](https://docs.vllm.ai/projects/vllm-metal/en/latest/installation/)。后者要求 Apple Silicon、macOS 15+，计划在宿主机独立环境运行。|先核对模型支持和许可，再评估 3B–4B 量化候选。与集群高负载错开。记录 TTFT、吞吐和内存，失败保留 Ollama 或 Mock。|
|8 发布|完善中英文 README、架构、部署、实验、第三方许可、AI 记录、演示与贡献说明。|新环境复现，核查密钥、隐私、许可证、测试与构建证据。正式推送或公开前取得项目所有者确认。|

## 实验设计（无结果）

- A 计划标注 60 条合成样本，正常、模拟敏感信息、无害指令冲突各 20 条。记录期望动作、命中规则与预期文本，按混淆矩阵统计 Precision、Recall、F1、误报率，另算脱敏正确率并逐条分析失败。
- B 同一后端、负载、预热、并发与生成参数下，比较直连 G0、空策略网关 G1、规则 G2、NeMo G3。记录平均值、P50/P95、成功率、吞吐和资源。分开记录网络成本。
- C 比较 Mock、云端、Ollama 与 vLLM-Metal。记录模型、量化、上下文、参数、硬件和不可控因素。Mock 仅作协议基线，非流式总耗时不能代替首 token 延迟。

## Phase 2.3 · 从配置到一次决策

[配置说明](policy-configuration.md)与[审计事件约定](audit-logging.md)给出字段细节。[验收记录](phase-2.3-report.md)给出观测结果。

```mermaid
flowchart TD
    A[create_app] --> B[限长读取本地 UTF-8 YAML]
    B --> C[受限 SafeLoader 检查键与结构]
    C --> D[Pydantic 校验版本和各阶段规则]
    D --> E[按注册顺序编译不可变快照]
    E --> F[应用实例持有输入与输出规则]
    B & C & D -->|失败| X[终止创建并报告固定类别]
```

### 正常完成或脱敏

```mermaid
sequenceDiagram
    participant C as 客户端
    participant G as 网关
    participant A as 审计
    participant M as 模型
    C->>G: POST 聊天
    G->>G: 创建请求 ID，校验并处理输入
    G->>A: INPUT ALLOW 或 MASK
    G->>M: 仅转发已处理消息
    M-->>G: 完整回复
    G->>G: 检查并构造安全回复
    G->>A: OUTPUT ALLOW 或 MASK
    G-->>C: 200 与 X-Request-ID
    G->>A: request_completed
```

### 输入拒绝

```mermaid
sequenceDiagram
    participant C as 客户端
    participant G as 网关
    participant A as 审计
    C->>G: POST 聊天
    G->>A: INPUT BLOCK
    G-->>C: 403 input_policy_blocked 和请求 ID
    G->>A: request_completed
```

### 输出拒绝

```mermaid
sequenceDiagram
    participant C as 客户端
    participant G as 网关
    participant M as 模型
    participant A as 审计
    C->>G: POST 聊天
    G->>A: INPUT ALLOW 或 MASK
    G->>M: 已检查消息
    M-->>G: 完整回复
    G->>A: OUTPUT BLOCK
    G-->>C: 403 output_policy_blocked 和请求 ID
    G->>A: request_completed
```

### 决策记录

|ADR|问题和候选方案|选择与理由|代价及后续|
|---|---|---|---|
|008 外部配置|动作写在应用里，每次修改需发版。比较 YAML、TOML 和代码常量|采用 YAML 和受限解析器，沿用 Pydantic 拒绝未知项，匹配器仍在代码注册|增加 PyYAML 依赖，启动前需验证配置|
|009 快照|每次读盘或创建实例时加载|工厂把校验后的映射编译为冻结对象和元组，两个阶段读相同实例版本。进程内测试无需触发生命周期事件|更新需重启，未来需验证多实例一致性|
|010 服务端 ID|客户端 ID 可能重复，ContextVar 需恢复|纯 ASGI 中间件在校验前生成 UUID，用复制后的请求 state 传递。响应开始时注入头，不读取正文|显式传递到需要审计的位置。未来跨服务需统一追踪协议|
|011 结构化事件|通用日志格式化器或显式事件输出|受控方法构造固定字段，JSON 行直接写 stdout。可注入输出函数，避免多实例重复注册 handler|同步写入会占用事件循环。后续评估异步采集成本|
|012 审计故障|写入失败时中止请求或保留安全决定|本机演示保留安全决定，固定告警写 stderr，检查器失败仍返回 503|审计可能丢失。若未来要求可靠交付，需要另行设计持久化和故障恢复|

后续认证和限流可以在请求 ID 建立后、模型调用前加入独立检查。监控可以聚合动作和耗时。当前只实现本地聊天入口，未实施这些后续能力。
