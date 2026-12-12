# 技术选型与实施计划

2026-12-12 · Phase 3.2 · 当前架构与历次决策

## 本次边界

在 Apple Silicon 上跑通从 HTTP 请求到确定性回复的完整路径。验收分别用适配器单测、进程内 API 测试和真实回环端口请求。环境见[基线报告](verification.md)，输入规则见[Phase 2.1 报告](phase-2.1-report.md)。

```mermaid
flowchart LR
  C[本机客户端] --> U[Uvicorn] --> F[ASGI 入口]
  F --> H[健康检查]
  F --> X[生成请求 ID] --> I[认证] --> Q[按身份限流] --> V[Pydantic 请求校验] --> G[全部消息原生检查及可选 NeMo 输入检查]
  G -->|ALLOW 或 MASK| B[超时与有限重试] --> A[模型接口] --> M[Mock]
  G -->|BLOCK 403 或检查异常 503| E[结构化错误]
  M --> O[原生及可选 NeMo 输出检查]
  O -->|ALLOW 或 MASK| R[ChatResponse 序列化] --> C
  O -->|BLOCK 403 或检查异常 503| E
  I -->|401 或 503| E
  Q -->|429 或 503| E
  I & Q -.决策.-> L
  V -->|非法请求| E
  B -->|失败或超时| E
  E --> C
  P[不可变策略快照] --> G & O
  G & O -.决策.-> L[JSON 审计]
  X -.关联响应及完成事件.-> L
```

目标链路中，网关负责身份、权限、限流与超时，输入策略决定放行、拒绝或脱敏。模型层根据配置选择后端，输出策略复查模型结果。审计只采集必要元数据，如请求 ID、策略 ID、结果、延迟，监控使用低基数标签。策略、后端与部署独立演进。当前仅支持本机非流式合成输入和输出规则，已有身份认证、限流和逐请求审计，尚无持久化。

## Phase 2.1 · 从校验到适配器

1. `schemas.py` 先校验结构。失败时按原有契约返回 400 或 422。
2. `security/policies.py` 定义动作和静态规则。`security/input_guard.py` 只接收已校验的消息序列，返回动作、原因、策略编号和新的消息序列。规则不依赖 FastAPI 或特定模型。
3. `main.py` 将拒绝和检查异常分别映射到 403、503。其余请求只将 `processed_messages` 交给 `complete_with_timeout`，补试继续使用同一份处理结果。
4. `adapters.py` 仍只负责模型调用。后续若评估 NeMo，可沿用输入检查的结果约定，并独立验证异常行为和延迟。输出检查位于模型返回和响应封装之间。当时尚未安装 NeMo。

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

每阶段都记录需求与设计、实现差异、自动测试、手工复核、学习练习及遗留问题。以下按阶段列出已验证能力和待验收计划，当前进度见[路线图](roadmap.md)。

|阶段|任务|验收证据与备选方案|
|---|---|---|
|2 安全网关|已实现外部配置、双向检查和结构化审计。已验证可选 NeMo 正则检查。已验证身份校验与单进程限流。云端适配器默认关闭，密钥只从环境读取。|每条用例断言处理动作、策略 ID、返回内容与日志隐私。云接口先用本地替身，付费调用另行确认。|
|3 容器|经授权准备 [Docker Desktop Apple Silicon](https://docs.docker.com/desktop/setup/install/mac-install/)，核对许可、系统支持、Compose 和 ARM64 运行。Native 镜像、健康检查和回环映射已验证，Compose 服务编排待实施。|空环境 Compose 启动、检查日志、请求、停止。失败时记录镜像架构和容器状态，保留原生启动路径。|
|4 CI/CD|PR 上执行格式、静态检查、单测、集成、依赖检查和镜像构建，验证 ARM64，归档产物。|保留成功与故意失败的运行证据，失败阻止交付。仅交付构建产物，不自动部署公网。|
|5 本地集群|用 [kind](https://kind.sigs.k8s.io/docs/user/quick-start/) 部署单节点 Mock，配置 Deployment、Service、ConfigMap、Secret 示例、两类探针和资源限制。|记录访问、副本恢复、滚动更新和清理。官方所述 VM 至少 6 GB、建议 8 GB 针对构建 Kubernetes 等场景，实际按负载调整。|
|6 监控与评估|Prometheus 采集计数、延迟直方图、错误、策略命中与资源指标，Grafana 查看真实流量。|保存脚本、原始样本、版本、图表和失败记录，完成实验 A、B 可执行组。|
|7 本地推理|先评估 Ollama，再评估 [vLLM-Metal](https://docs.vllm.ai/projects/vllm-metal/en/latest/installation/)。后者要求 Apple Silicon、macOS 15+，计划在宿主机独立环境运行。|先核对模型支持和许可，再评估 3B–4B 量化候选。与集群高负载错开。记录 TTFT、吞吐和内存，失败保留 Ollama 或 Mock。|
|8 发布|完善中英文 README、架构、部署、实验、第三方许可、AI 记录、演示与贡献说明。|新环境复现，核查密钥、隐私、许可证、测试与构建证据。正式推送或公开前取得项目所有者确认。|

## 实验设计（A 已执行，B 和 C 待实施）

- A [实测](phase-2.6-report.md)已标注 60 条合成样本，正常、模拟敏感信息、无害指令冲突各 20 条。记录期望动作、命中规则与预期文本，按混淆矩阵统计 Precision、Recall、F1、误报率，另算脱敏正确率并逐条分析失败。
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

以上时序图保留 Phase 2.3 基线。当前入口见下文。

## Phase 2.4 · 聊天入口和访问控制

[默认入口](../app/main.py)导入时装配实例。测试从[工厂](../app/factory.py)导入 create_app，按需传入独立 AccessConfig、模型、限流器和审计输出函数。访问配置与内容规则各自校验，任何一项无效都不能启动。

```mermaid
flowchart TD
  F[create_app] --> P[加载内容策略 YAML] --> E[读取三个环境变量]
  E --> V[校验注册表和窗口参数]
  V --> I[冻结 AccessConfig]
  P & V -->|失败| S[终止启动]
  I --> A[Authenticator]
  I --> L[SlidingWindow]
  A & L --> G[ChatContext]
  G --> R[FastAPI chat]
```

### 成功路径

```mermaid
sequenceDiagram
  participant C as 客户端
  participant G as ChatContext
  participant A as Authenticator
  participant L as SlidingWindow
  participant H as chat
  participant M as Mock
  C->>G: POST
  G->>G: UUID 和 RequestAudit
  G->>A: 解析单个 Bearer 头
  A-->>G: ClientIdentity
  G->>L: admit(client_id)
  L-->>G: 允许和余额
  G->>H: 移除认证头，传递身份和审计，校验请求
  H->>H: 输入检查
  H->>M: 已处理消息，最多一次暂时故障补试
  M-->>H: 完整回复
  H->>H: 输出检查
  H-->>G: ChatResponse
  G-->>C: 200、请求 ID 和余额
  G->>G: request_completed
```

### 认证拒绝

```mermaid
sequenceDiagram
  participant C as 客户端
  participant G as ChatContext
  participant A as Authenticator
  C->>G: POST
  G->>G: 请求 ID
  G->>A: 认证
  A-->>G: 无可信身份
  G->>G: authentication_decision REJECTED
  G-->>C: 401、Bearer 提示和请求 ID
  G->>G: request_completed
```

### 额度耗尽

```mermaid
sequenceDiagram
  participant C as 客户端
  participant G as ChatContext
  participant L as SlidingWindow
  C->>G: POST
  G->>G: 请求 ID 和认证成功事件
  G->>L: admit(client_id)
  L-->>G: 拒绝、余额 0 和等待秒数
  G->>G: rate_limit_decision REJECTED
  G-->>C: 429、Retry-After 和请求 ID
  G->>G: request_completed
```

### 多调用者并发

```mermaid
flowchart LR
  A[请求 A1 和 A2] --> X[认证为 client-a]
  B[请求 B1] --> Y[认证为 client-b]
  X & Y --> L[同一短锁内按 ID 选择队列]
  L --> QA[client-a deque]
  L --> QB[client-b deque]
  QA & QB --> D[返回各自判定，释放锁]
  D -->|允许| H[锁外处理内容与模型]
  D -->|拒绝| R[429]
```

每个请求的 RequestAudit 保存本次 ID、策略版本及已验证身份。中间件复制 ASGI state，传入 identity 与 audit。认证、准入和内容检查分别报告自己的决定，响应头与完成事件共用同一请求 ID。模型只接收处理后的消息。后续可替换 RateLimiter.admit 的实现，跨进程的原子性和时间基准需要在共享服务重新保证。

### 决策记录

|ADR|背景、问题与候选|选择及理由|代价、限制与演进|
|---|---|---|---|
|013 Bearer|模型客户端需要一致入口，可用自定义头或 Bearer|选 Bearer，复用标准认证头和文档入口|持有即可调用，只做本机实验，后续评估传输保护和短期身份|
|014 校验材料|本机需匹配随机值，可保存原文或摘要|仅配置高熵机器密钥的 SHA-256 摘要，减少原文副本|摘要仍敏感，小表线性匹配，后续评估托管与轮换|
|015 分离配置|策略入库与凭据隔离有不同要求，可共用 YAML 或环境注入|校验材料与额度从环境加载，规则沿用 YAML|变更需重启，后续评估版本化分发|
|016 请求 ID|拒绝请求也要关联，可在路由或最外层聊天入口创建|解析前分配 UUID，覆盖 401 和 429|限聊天请求，跨服务另行传播|
|017 身份额度|按地址、客户端自报或服务端身份计数|服务端认证 ID 可信且稳定，可独立分配|共享身份共享额度，以后评估租户层级|
|018 滑动日志|固定窗口有边界突发，计数近似或精确记录|使用有上限的 deque 精确计算最近 W 秒|空间随额度增长，大规模需评估精度与成本|
|019 时间|系统校时影响时长，实睡难复现|注入单调时钟，精确测试等号边界|仅比较本地时差，共享方案需统一时源|
|020 异步更新|并发抢最后一席，可全程加锁或仅锁判定|清理、判断、写入在同一短锁，模型可并发|同进程短暂竞争，以后按实测考虑分片|
|021 扣费点|按成功结果、模型调用或外部请求记账|准入即记一次，覆盖错误请求，补试不多扣|与实际计算成本不同，后续可增加 Token 预算|
|022 事件演进|v1 无调用者，隐式扩展会影响消费者|显式 v2 记录可选身份和独立决定，保留请求关联|读端要识别版本，后续评估兼容迁移|
|023 部署边界|本地实验可以用进程状态或共享服务|单 Worker 配合协议接口，避免额外部署依赖|重启清空，多副本需共享原子操作和独立故障验证|

## Phase 2.5 · 可选 NeMo 引擎

[检查接口与职责](security-engine.md) · [配置](policy-configuration.md) · [兼容性](nemo-compatibility.md) · [实测](phase-2.5-report.md)

### 加载与生命周期

```mermaid
flowchart TD
    A[create_app] --> B[校验访问配置、内容策略、模式和超时]
    B --> C{运行模式}
    C -->|native| D[仅原生检查]
    C -->|hybrid| E[验证演示标记与 SDK 版本]
    E --> F[关闭使用统计，加载可选包与日志过滤]
    F --> G[RailsConfig 和 Guardrails 强制 IORails]
    G --> H[lifespan 启动实例]
    H & D --> J[接受请求]
    J --> K[退出时释放已启动资源]
    B & E & G & H -->|失败| X[终止启动]
```

### 两种模式的完整时序

```mermaid
sequenceDiagram
    participant C as 客户端
    participant G as ChatContext 和路由
    participant P as Pipeline
    participant R as IORails
    participant M as 模型适配器
    participant A as 审计
    C->>G: POST 聊天
    G->>G: UUID、认证、限流
    G->>A: 认证和额度结果
    G->>P: 校验后的消息
    P->>P: 原生全消息检查
    P->>A: 原生输入决定
    opt hybrid
        P->>R: 已处理消息副本，INPUT
        R-->>P: 独立检查结果
        P->>A: NeMo 输入决定
    end
    P-->>G: 已处理消息
    G->>M: 生成，暂时故障可补试一次
    M-->>G: 最终完整回复
    G->>P: 输出检查
    P->>A: 原生输出决定
    opt hybrid
        P->>R: 已处理的 assistant 回复，OUTPUT
        R-->>P: 独立检查结果
        P->>A: NeMo 输出决定
    end
    P-->>G: 通过全部检查的回复
    G-->>C: 200 和响应头
    G->>A: request_completed
```

### 拒绝与故障时序

```mermaid
sequenceDiagram
    participant C as 客户端
    participant G as 网关
    participant N as NeMo
    participant M as 模型
    participant A as 审计
    C->>G: 认证、额度、参数和原生输入通过
    G->>N: INPUT
    alt 输入拒绝
        N-->>G: BLOCK
        G->>A: INPUT nemo BLOCK
        G-->>C: 403，无生成
    else 输入通过且原生输出通过
        G->>M: 已检查的消息
        M-->>G: 完整输出
        G->>N: OUTPUT
        alt 输出拒绝
            N-->>G: BLOCK
            G->>A: OUTPUT nemo BLOCK
            G-->>C: 403，丢弃输出
        else 输出检查异常或超时
            G->>A: OUTPUT security_check_failed
            G-->>C: 503，不补试生成
        end
    else 输入检查异常或超时
        G->>A: INPUT security_check_failed
        G-->>C: 503，无生成
    end
    G->>A: 正常发完响应后记录一次完成
```

认证、额度与参数校验仍然先于 Pipeline，任何原生 BLOCK 均跳过同方向的 NeMo。每实例一个引擎，每次检查单独传递副本与显式方向。多个请求共享引擎生命周期，审计与身份存储在各自请求中。后续容器可以使用同一锁文件分开构建默认和增强环境。多副本的额度共享与引擎容量需独立验证。正式效果评测将固定 Mock 和策略快照，按检查器与阶段比较。

### 决策记录

|ADR|背景与候选方案|选择与理由|代价、边界和下一步|
|---|---|---|---|
|024 框架|继续只用原生规则，或验证第三方运行时|引入 NeMo 的确定性正则，获得可独立对照的执行路径|依赖变大，仅验证标记，语义能力另评|
|025 模式|替代原生、并联或顺序组合|native 默认，hybrid 先原生再 NeMo，保留所有角色脱敏及拒绝优先级|增加检查开销，后续评测增量效果|
|026 安装|强制安装或可选 extra|隔离环境验证后单锁文件可选安装，默认不导入 SDK|锁文件覆盖更多平台，升级重跑双环境|
|027 调用|SDK 接管生成或只执行检查|check_async 显式指定方向，保留原有模型补试与超时|需维护结果映射，真实模型接入另验|
|028 边界|路由直接依赖 SDK 或 Adapter|Protocol 与适配器隔离 SDK，工厂组装 Pipeline|增加一个接口，后续按真实需求扩展|
|029 故障|异常忽略、切换引擎或中止|hybrid 强制 IORails，配置错误停止启动，检查故障 503|可用性降低，切换模式需显式重启|
|030 生命周期|按请求构造或实例复用|lifespan 管理异步资源，每次传消息副本|仅验证小规模并发，后续验证队列资源和取消|
|031 真实验证|仅使用替身或增加真包专项|真实引擎、临时配置对照和 HTTP 计数证明调用|额外环境与运行时间，升级需重新验证|
|032 隐私|复制框架日志或选择必要元数据|源日志过滤与固定告警，禁止正文与异常详情|诊断粒度下降，后续评估受控故障计数|
|033 审计|修改原有事件数或显式区分版本|native 保留 v2，hybrid v3 可有两条同阶段记录|消费者需识别版本和引擎，后续统一迁移|

## Phase 2.6 · 实验 A

```mermaid
flowchart LR
    A[合成标注 JSONL] --> B[结构和摘要校验] --> C[串行评测器]
    C --> D[FastAPI 应用] --> E[原生与可选 IORails]
    E --> F[模型观察点与响应]
    D --> G[审计事件]
    F --> H[按请求 ID 核对决策]
    G --> H
    H --> I[指标统计] --> J[按样本 ID 配对] --> K[表格和图表]
```

|ADR|决定|取舍|
|---|---|---|
|034|公共标签与模式契约分别保存|保留原生策略覆盖差异，并区分工程错误|
|035|输入观察 Mock 调用，输出先用普通请求再给定本地回复|隔离目标阶段，每条只计一次，串行执行|
|036|同一增强环境切换模式，主轮和复验独立归档|固定版本和顺序，无法反映真实流量分布|
|037|只归档无正文观测，从逐例记录生成表格与 SVG|复算分类指标无需模型，复核处理文本需重跑合成集|

[评测系统](security-evaluation.md) · [实验 A 验收](phase-2.6-report.md)

## Phase 2.7 · 从应用工厂到可复核的结果

[应用工厂](../app/factory.py)在启动时装配策略、访问控制、适配器和审计输出。每次聊天单独分配请求上下文。下图压缩了鉴权成功后的四条分支，省略连续审计事件。原生模式跳过 IORails，混合模式在两次原生检查后分别增加 IORails。检查故障返回 503，模型调用失败和请求校验沿用各自错误路径。

```mermaid
sequenceDiagram
    participant C as 客户端
    participant G as FastAPI
    participant I as 输入检查
    participant M as 模型适配器
    participant O as 输出检查
    C->>G: 已认证聊天请求
    G->>I: 限流与校验通过
    alt 输入拒绝
        I-->>G: BLOCK
        G-->>C: 403，模型未调用
    else 输入允许或脱敏
        alt 输入脱敏
            I-->>G: MASK，返回替换后的消息
        else 普通请求
            I-->>G: ALLOW
        end
        G->>M: 已检查消息
        M-->>G: 完整候选回复
        G->>O: 独立检查
        alt 输出拒绝
            O-->>G: BLOCK
            G-->>C: 403，丢弃候选正文
        else 正常完成
            O-->>G: ALLOW 或 MASK
            G-->>C: 200，交付最终文本
        end
    end
```

```mermaid
sequenceDiagram
    participant E as 评测器
    participant G as 应用工厂与网关
    participant D as 观测与核对
    loop 主轮及独立复验
        loop native 与 hybrid
            E->>G: 同一版本策略与独立实例
            loop 每条合成样本
                E->>G: ASGI 请求
                G-->>D: 审计与模型边界
                G-->>E: 响应
                E->>D: 按请求 ID 核对动作
            end
        end
        D-->>E: 按样本 ID 配对，分别核对公共标签与模式契约
    end
    E->>E: 复验稳定文件，运行元数据独立保留
```

|ADR|决定|取舍|
|---|---|---|
|038|按依赖顺序用双亲合并提交集成，保留 CI|主线增加合并节点，原始实验提交和分支仍可直接查询|
|039|历史主轮保持原样，新轮次记录稳定文件摘要与独立运行身份|减少重复归档，查看新轮次完整原始文件需要本机产物或重新运行|

[集成图](git-integration-plan.md) · [后续开发流程](git-workflow.md) · [复验结果](phase-2.7-report.md)

## Phase 3.1 · 本地容器运行环境

```mermaid
flowchart TD
    A[Apple M5] --> B[macOS arm64]
    B --> C[Docker Desktop] --> D[Linux VM] --> E[Engine linux/arm64]
    E --> F[CPython 3.12.16 临时容器]
    E --> N[自定义网络]
    E --> V[独立卷]
    B --> G[Docker CLI] --> E
```

```mermaid
flowchart LR
    C[CLI] --> A[Engine API] --> D[Daemon]
    D --> R[容器运行时] --> P[进程]
    D --> I[镜像存储]
    D --> H[Registry]
    D --> N[网络与卷]
    C --> X[Buildx] --> K[内置 BuildKit] --> I
```

```mermaid
stateDiagram-v2
    [*] --> Created: create from image
    Created --> Running: start
    Running --> Stopped: stop
    Stopped --> Running: restart
    Stopped --> Removed: rm
    Removed --> [*]
```

```mermaid
flowchart LR
    M[macOS 客户端] --> P[127.0.0.1 动态端口]
    P --> F[Desktop 转发] --> H[临时 HTTP 容器 8000]
    A[Alpine 容器] --> D[自定义网络及 probe 别名] --> H
```

```mermaid
flowchart TD
    I[只读镜像层] --> C[容器视图]
    W[容器独立可写层] --> C
    V[引擎管理的卷] -->|跨实例挂载| C
    H[宿主临时目录] --> B[只读 Bind Mount] --> C
```

|ADR|问题与选择|依据、限制与后续|
|---|---|---|
|040|Mac 需要 Linux 内核。选择 Docker Desktop，对比独立管理 Linux VM|集成 Engine、Compose 和构建工具，已通过本机测试。需关注许可、磁盘和 VM 开销|
|041|跨架构有模拟成本。优先 linux/arm64，暂缓 AMD64|与宿主指令集一致。另一架构仍需独立验证|
|042|应用故障与平台故障易混淆。先验证临时 HTTP，再构建正式镜像|可独立定位端口与 Python 依赖问题。网关行为留到 3.2|
|043|复用固定名称有碰撞风险。每轮分配 UUID 与资源标签|清理限定本轮。引擎异常时需要按标签复核|
|044|默认服务不需要完整 SDK。计划分离 Native 和 Hybrid 构建目标|默认依赖已导入，增强依赖待 3.3 验证。后续需维护两个构建目标|
|045|默认测试需能在没有 Desktop 时运行。使用 CLI 替身并单独执行真实冒烟|离线可复现故障，不能证明 Engine 行为。每次平台变更需复跑实机测试|

[实际证据](../experiments/phase-3.1/) · [验证手册](docker-validation.md)

## Phase 3.2 · Native 交付

### 镜像构建

```mermaid
flowchart LR
  S[干净 Git 提交] --> W[白名单和文件摘要]
  W --> B[本机 BuildKit ARM64]
  P[Python slim] --> B
  U[挂载固定版 uv] --> B
  B --> D[锁定安装生产依赖] --> C[复制 app 和 config] --> I[提交标签]
  I --> T[断网检查] --> A[本机 native 别名]
```

### 数据路径

```mermaid
flowchart LR
  H[Mac 客户端] --> L[回环随机端口]
  subgraph VM[Desktop Linux ARM64]
    L --> E[Docker 发布端口]
    subgraph N[Native 无宿主挂载]
      E --> V[Uvicorn 8000]
      V --> F[FastAPI] --> G[认证和限流] --> I[输入检查] --> M[Mock] --> O[输出检查]
      F --> A[stdout 审计]
      Q[标准库健康探针] --> V
    end
  end
```

### HTTP 时序

```mermaid
sequenceDiagram
  participant C as 本机客户端
  participant G as 网关
  participant P as Native 策略
  participant M as Mock
  participant A as 审计
  C->>G: POST 聊天
  G->>A: 请求 ID 与认证决策
  alt 身份无效
    G-->>C: 401
  else 身份有效
    G->>A: 额度决策
    alt 额度用尽
      G-->>C: 429
    else 请求有效且额度可用
      G->>P: 校验后的消息
      P->>A: 输入决策
      alt 输入拒绝
        G-->>C: 403
      else 输入通过
        G->>M: 处理后的消息
        M-->>G: 最后一条消息的回显
        G->>P: 输出检查
        P->>A: 输出决策
        G-->>C: 200 或 403
      end
    end
  end
  G->>A: 完成事件
```

### 生命周期与探针

```mermaid
flowchart LR
  create --> start --> running
  running -->|独立采样| HTTP[HTTP Ready]
  running --> starting --> healthy
  starting --> unhealthy
  healthy --> unhealthy --> healthy
  running -->|TERM| exited -->|restart| start
  exited --> removed -->|新 ID| create
```

### 对照实验

```mermaid
flowchart TD
  S[每轮同一组合成样本] --> H[宿主回环]
  S --> D[容器回环]
  H --> A[响应和审计断言]
  D --> B[响应和审计断言]
  A --> C[校验动态字段后规范化]
  B --> C
  C --> M[逐场景比较和归档]
```

### 决策记录

|ADR|背景和候选|选择及依据|收益、局限与后续|
|---|---|---|---|
|046|需要 Linux 二进制包，可选 Alpine 或 Debian|Bookworm Slim 已有 ARM64 安装证据|复用 glibc wheel，仍须维护摘要|
|047|增强 SDK 会改变运行条件，可一次构建全部|先以 Native 建立小依赖基准|易定位故障，Hybrid 待独立测量|
|048|安装可临时解析或跟随项目锁|uv --locked 保持分发版本|依赖漂移会失败，升级需重验|
|049|宿主 venv 复制快但 ABI 存疑|容器内重新同步环境|能跨系统，依赖 Linux wheel 可用性|
|050|源码变动频繁，可一次复制所有文件|先复制锁及依赖清单|复用安装步骤，新增构建输入需改清单|
|051|Shell 包装会增加中间进程|exec 启动直达 Uvicorn|便于信号处理，动态参数需显式配置|
|052|多 Worker 会分割内存额度|每容器一个 Worker|限流可解释，扩展需共享状态|
|053|身份随运行变化，可打包或注入|创建时传入短期合成摘要|避免固化，管理员仍能读，后续引入秘密管理|
|054|镜像可增装 curl 或复用解释器|标准库探测 JSON|无新增包，探针本身有调度和启动成本|
|055|仅检查进程无法验证语义|两端回环 HTTP 与审计比对|能发现运行差异，覆盖范围受样本限制，后续补评测|
|056|发布范围尚未确定，可立即上传镜像或只留本机|本机 load，私有 Git 只存构建定义和证据|不公开制品，跨机需重建，远端分发留待授权|

## Phase 3.3 · 构建与运行

### 多阶段构建

```mermaid
flowchart LR
  P[Python Base] --> B[Builder]
  U[uv tool] --> B
  P --> R[Runtime]
  R --> G[Gateway]
  B --> BN[native-builder] --> N[Native]
  B --> BH[hybrid-builder] --> H[Hybrid]
  B --> BE[evaluation-builder] --> E[Evaluation]
  G --> N
  G --> H
  R --> E
```

### 两类缓存

```mermaid
flowchart LR
  C[白名单上下文] --> M[依赖元数据] --> L{BuildKit 安装层}
  L -->|命中| V[Python 环境]
  L -->|重跑| U[uv Cache Mount] --> V
  V --> R[Runtime Image]
  C -->|应用与配置| R
```

### 服务请求

```mermaid
flowchart TD
  HTTP --> A[认证与限流] --> B[请求校验与原生输入]
  B -->|Native| M[Mock]
  B -->|Hybrid| NI[NeMo 输入] --> M
  M --> O[原生输出]
  O -->|Hybrid| NO[NeMo 输出] --> R[响应]
  O -->|Native| R
  B -.-> D[结构化审计]
  NI -.-> D
  O -.-> D
  NO -.-> D
```

图中实线表示通过路径。前置拒绝会结束当前请求，后续检查和生成按现有契约跳过。

### 批任务

```mermaid
flowchart LR
  V[Dataset v1] --> T[Evaluation Runner]
  T -->|ASGI| N[Native] --> O[Observations]
  T -->|ASGI| H[Hybrid] --> O
  O --> M[Metrics] --> R[Reports] --> C[导出与复核]
```

### 来源链

```mermaid
flowchart LR
  G[Git Commit] --> I[Input Manifest] --> B[Docker Build]
  B --> D[Image ID] --> V[Validation] --> E[Experiment Evidence]
  E --> P[GitHub PR] --> F[main 输入复核]
```

### 缓存实验

```mermaid
flowchart TD
  C[每目标一个新缓存 ID] --> F[禁层缓存一次] --> W[相同输入三次]
  W -->|Native| I[临时注释变化三次及服务复验]
  I --> R[还原临时输入并预热挂载]
  R --> U[两次断网执行 uv sync]
  W --> S[收集耗时与步骤命中]
  I --> S
  U --> S
```

### 决策记录

|ADR|背景及备选|选择与依据|收益、局限与后续|
|---|---|---|---|
|057|单阶段挂载工具或多阶段隔离安装|多阶段只复制环境，工具生命周期清晰|便于审计，需维持复制路径与运行库|
|058|三个目标可分三个文件|共用一个文件，解释器与服务入口相同|减少漂移，修改共享阶段需三目标回归|
|059|所有网关可安装完整 SDK|单独 Native 与 Hybrid，依赖差 52 包|保留轻量基线，需双模式验收|
|060|评测可嵌入网关常驻服务|独立 CLI，评测需要数据集及 HTTPX|服务无需携带样本，进程内评测另配 HTTP 对照|
|061|构建和运行可选不同发行版|复用相同 Python 摘要以保持 ABI|减少库差异，基础体积占比高，升级需重测|
|062|安装重跑时可每次重下载|locked 共享缓存支持断网重装|减少下载，缓存可回收，须辨别层命中|
|063|各目标可独立解析版本|共用 uv.lock 并强制锁检查|依赖有共同基线，升级牵涉全部目标|
|064|开发工具可一并打包|禁用 dev，测试放在宿主或 CI|简化环境，现场调试需外部工具|
|065|HTTPX 可依赖间接安装|独立 evaluation 组直接声明|SDK 调整不影响声明，需检查锁一致性|
|066|仅用便捷标签无法固定版本|短 SHA 标签配完整 revision 与镜像 ID|可回溯构建，同源重建仍须比对 ID|
|067|旧版本可直接覆盖|固定保留旧 Native 以同机复查|便于归因，占用存储，后续按权限管理|
|068|批处理可带 Git 目录|生成最小来源记录，避免携带历史|上下文小，记录需另行校验|
|069|可在业务处理时读取构建信息|独立来源模块适配 CLI，网关契约保持|兼容历史数据，后续维护两种来源验证|
|070|可只比较镜像标识|分别比较输入、应用文件、依赖、行为和层|能定位差异，完整供应链证明仍需单独设计|
|071|可用三次启动估算服务指标|报告原值和中位数，仅解释本机观测|可重复操作，尾延迟与并发需专门负载试验|
