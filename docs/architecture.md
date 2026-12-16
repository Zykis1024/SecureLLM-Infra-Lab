# 技术选型与实施计划

[完整系统架构与请求时序](system-design.md) · [文档导航](README.md)

Phase 3.4 基线与后续决策。当前云端路径见 [Phase 7](deepseek.md)，各阶段状态见[路线图](roadmap.md)。

## 默认 Mock 路径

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

目标链路中，网关负责身份、权限、限流与超时，输入策略决定放行、拒绝或脱敏。模型层根据配置选择后端，输出策略复查模型结果。审计只采集必要元数据，如请求 ID、策略 ID、结果、延迟，监控使用低基数标签。策略、后端与部署独立演进。默认 Mock 路径只支持非流式合成消息。启用云端适配器后可用审核后 SSE 和本机 SQLite 预算账本。当前逐请求审计不提供持久化保证。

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
|2 安全网关|已实现外部配置、双向检查和结构化审计。已验证可选 NeMo 正则检查。已验证身份校验与单进程限流。云端适配器默认关闭。Phase 7 通过环境配置指定上游密钥文件路径，本机便捷命令使用私有目录。|每条用例断言处理动作、策略 ID、返回内容与日志隐私。云接口先用本地替身，付费调用另行确认。|
|3 容器|经授权准备 [Docker Desktop Apple Silicon](https://docs.docker.com/desktop/setup/install/mac-install/)，核对许可、系统支持、Compose 和 ARM64 运行。Native 镜像、健康检查和回环映射已验证，Compose 双服务与离线任务已验证。|空环境 Compose 启动、检查日志、请求、停止。失败时记录镜像架构和容器状态，保留原生启动路径。|
|4 CI/CD|PR 上执行格式、静态检查、单测、集成、依赖检查和镜像构建，托管 CI 验证 Linux AMD64，本地另验 ARM64，归档产物。|保留成功与故意失败的运行证据，失败阻止交付。仅交付构建产物，不自动部署公网。|
|5 本地集群|用 [kind](https://kind.sigs.k8s.io/docs/user/quick-start/) 部署单节点 Mock，配置 Deployment、Service、ConfigMap、Secret 示例、两类探针和资源限制。|记录访问、副本恢复、滚动更新和清理。官方所述 VM 至少 6 GB、建议 8 GB 针对构建 Kubernetes 等场景，实际按负载调整。|
|6 监控与评估|Prometheus 采集计数、延迟直方图、错误、策略命中与资源指标，Grafana 查看真实流量。|保存脚本、原始样本、版本、图表和失败记录，完成实验 A、B 可执行组。|
|7 云端推理|[DeepSeek 网关](deepseek.md)，默认 Mock，显式启用 Flash|双协议小样本实测与隔离环境复核，不要求本地模型。|
|8–8.1 独立验收与整改|核对接口、复算证据、补测运维恢复，严格比较镜像层与 ID。|[工程整改与复验](phase-8.1-report.md)|
|9 发布准备|完善中英文 README、架构、部署、实验、第三方许可、AI 记录、演示与贡献说明。|新环境复现，核查密钥、隐私、许可证、测试与构建证据。正式推送或公开前取得项目所有者确认。|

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

## Phase 3.4 · 运行配置与验收

下图描述本机加固组。基线保留镜像默认用户和相同 CPU、内存配额，便于[对照](docker-runtime-benchmarks.md)。

### 容器运行

```mermaid
flowchart LR
  I[固定镜像 ID] --> P[Runtime Profile] --> E[Docker Engine] --> C[Linux ARM64 容器]
  C --> F[单 Worker FastAPI]
  C --> B[离线 Evaluation CLI]
```

### 配置管理

```mermaid
flowchart LR
  Y[runtime.yaml] --> L[严格 YAML 加载] --> V[Pydantic 校验策略版本 1] --> O[目标与 Profile] --> A[参数数组] --> C[创建容器]
  V -->|失败| S[停止并给出错误类型]
```

### 身份与权限

```mermaid
flowchart LR
  U[USER 与运行身份] --> D[UID 和 GID 65532] --> P[PID 1]
  C[CapDrop ALL] --> P
  N[NoNewPrivs 1] --> P
  R[只读根目录] --> P
  P --> V[进程状态与配置对照]
```

### 存储与导出

```mermaid
flowchart LR
  I[只读镜像文件] --> A[应用与配置]
  I --> V[Python 环境]
  A --> P[业务进程]
  V --> P
  P --> T[tmpfs 64 MiB]
  P -->|仅导出任务| R[独立 results 绑定] --> H[宿主实验目录]
  H -->|两轮结果只读| B[复核任务]
```

### 资源治理

```mermaid
flowchart LR
  M[M5 24 GiB] --> V[Desktop Linux VM] --> E[Engine 与 cgroup v2] --> L[1 CPU 和 1 GiB 与最多 128 个任务] --> P[应用进程]
  P --> S[服务三阶段采样]
```

### 验收流程

```mermaid
flowchart LR
  B[运行 Baseline] --> H[运行 Hardened]
  B --> C[每组配置核验]
  H --> C
  C --> A[业务与生命周期验证] --> P[两轮规范化结果对照] --> M[汇总运行时与资源] --> R[脱敏归档]
  A -->|每轮结束| D[按运行标签清理]
```

### ADR 072–089

|ADR|背景|备选|决定|原因|收益|局限|后续影响|
|---|---|---|---|---|---|---|---|
|072|运行参数因目标不同|为每种参数构建镜像|独立 YAML|运行选择不参与构建|同镜像可对照|仍需宿主工具|维护独立策略版本|
|073|旧脚本是历史参照|仅验加固组|两组同机顺序运行|区分功能与环境变化|可逐项求差|存在顺序效应|保留原始时间序列|
|074|服务只读文件并监听高端口|沿用 root|普通用户运行|无需管理系统|减少可用权限|受目录属主限制|导出任务核验写权限|
|075|跨目标身份需一致|依赖用户名|固定 65532 组和用户|内核检查数值|便于对照|共享目录可能冲突|换环境复测文件权限|
|076|网关不管理设备|默认能力集合|加固丢弃 ALL|业务无需额外能力|权限范围明确|不覆盖内核所有约束|新组件需重验|
|077|进程可能执行子程序|只指定初始用户|设置 NoNewPrivileges|约束执行后的权限变化|可从状态确认|不撤销已有权限|检查 NoNewPrivs|
|078|运行时无需改代码|保留可写层|加固只读根|隔离持久文件变化|写路径明确|依赖可能写缓存|验证 SDK 兼容性|
|079|Python 需要临时位置|开放整个工作目录|独立 64 MiB tmpfs|文件可随停止清理|限制写入容量|占用内存|长期结果另存|
|080|评测结束后仍要比对|放在临时内存|为各导出任务绑定独立目录|避免停止后丢失|宿主可复核|平台共享语义不同|复核任务只读|
|081|本机预算有限|沿用全机资源|1 CPU 及 1 GiB|统一对照条件|减少相互影响|未测饱和点|后续按负载调参|
|082|线程也消耗任务名额|仅限内存|加固限制 128|独立限制任务数|预算可检查|并行负载可能受限|增加 Worker 时复核|
|083|只需本机 HTTP|全接口固定端口|回环动态端口|避免无意对外发布|降低端口冲突|不能控制出站|每次解析并核验端口|
|084|离线数据已随镜像交付|默认桥接|批作业 network none|无需外部通信|可验证离线依赖|不能测服务发现|跨服务另设实验|
|085|健康响应信息有限|单看 200|配置与业务分别断言|两者可独立出错|定位更明确|运行时长增加|分别保存检查结果|
|086|锁文件包含多套依赖|只读锁文件|采集 Python 和系统包|交付环境是选择后的集合|目标可比|遗漏非包管理文件|记录范围与摘要|
|087|构建输入无变化|全部重建|按历史 ID 复用|固定实验自变量|保留缓存与原镜像|依赖本机已有镜像|失配时终止|
|088|宿主工具独立演进|只记当前 HEAD|分别记录镜像源与工具提交|解释同一镜像不同行为|可回溯|须保留多个版本|附独立策略摘要|
|089|启动和资源样本很少|推断容量或尾延迟|保留观测与中位数|样本不足以外推|结论易复查|无法建立 SLO|后续单独评测负载|

## Phase 3.5 · Compose

### 宿主和引擎
```mermaid
flowchart TD
 Host --> Desktop[Docker Desktop] --> Engine[Docker Engine] --> P[Compose Project]
 P --> G[Gateway Services]
 P --> E[Evaluation Job + Reader]
 P --> C[Integration Client]
```

### 依赖由启动器选择
```mermaid
flowchart LR
 N[Native Gateway] --> H[Healthcheck + HTTP]
 Y[Hybrid Gateway] --> H
 H -->|仅已选目标| C[Integration Client]
 subgraph Offline
 E[Evaluation Job] --> R[Reader]
 end
```

### 网络拓扑
```mermaid
flowchart LR
 L[Host loopback] --> P[两个动态端口]
 subgraph Bridge
 D[Docker DNS] --> N[gateway-native 8000]
 D --> Y[gateway-hybrid 8000]
 C[Client] --> D
 end
 P --> N
 P --> Y
 E[Evaluation and Reader] --> X[network_mode none]
```

### 内部 HTTP 允许路径
```mermaid
sequenceDiagram
 participant C as Integration Client
 participant D as DNS
 participant G as Gateway
 participant A as Authentication
 participant L as Rate Limit
 participant S as Security Pipeline
 participant M as Mock Model
 participant T as Audit
 C->>D: 查询服务名
 D-->>C: 当前网络地址
 C->>G: HTTP 8000
 G->>A: 身份
 G->>L: 配额
 G->>S: 输入
 G->>M: 生成
 M-->>G: 文本
 G->>S: 输出
 G->>T: 记录决策
 G-->>C: Response
```

### 报告生命周期
```mermaid
flowchart LR
 E[Evaluation Job] --> V[(Named Volume)] --> R[Run ID]
 R --> A[第一轮]
 R --> B[第二轮]
 A --> C[只读复核]
 B --> C
 C --> D[宿主导出] --> F[归档摘要]
 D -->|复核后| G[清理临时卷]
```

### 配置流
```mermaid
flowchart TD
 P[Runtime Policy] -->|对照| C[Compose Configuration]
 C --> R[Resolved Configuration] --> D[Docker Engine]
 D --> I[Runtime Inspection] --> V[Validation Evidence]
 P --> I
```

### 状态与动作
```mermaid
stateDiagram-v2
 [*] --> Created: create
 Created --> Running: start
 state Running {
   [*] --> Starting
   Starting --> Healthy
   Starting --> Unhealthy
   Healthy --> Unhealthy
   Unhealthy --> Healthy
 }
 Running --> Exited: stop
 Exited --> Running: start
 Running --> Running: restart 同 ID
 Running --> Created: recreate 新 ID
 Exited --> [*]: down 移除
```

Exited 表示已停止。重启、替换与移除是动作，Unhealthy 是可能状态，未注入故障。

### 自动验收
```mermaid
flowchart TD
 A[Environment Preflight] --> B[Compose Validation] --> C[Image Verification] --> D[Project Creation]
 D --> E[Healthcheck] --> F[Runtime Validation] --> G[HTTP Integration]
 G --> H[第三轮生命周期与资源观测] --> I[网关项目清理]
 I --> J[Offline Evaluation] --> K[Persistence Verification] --> L[Cleanup] --> M[Evidence Archive]
```

每个项目单独清理。图按验收类型归组，单容器对照在各轮交替进行。

## ADR 090–113

|ADR|背景|备选|决定|理由|收益|限制|后续影响|
|---|---|---|---|---|---|---|---|
|090|跨容器联调|逐条 run|Compose 描述拓扑|需要共同生命周期|可整体核查|限一台引擎|保留独立对照|
|091|工具需找到入口|生成临时 YAML|根目录 compose.yaml|标准命名|可静态审查|受环境影响|显式传文件|
|092|控制实验变量|重新构建|复用三镜像|输入摘要一致|可比较|本地须存在|校验 ID|
|093|两套包集|单服务切换|两个服务|同时运行|身份明确|重复实例|分别采样|
|094|并非总需双服务|多个覆盖文件|按 profile 选择|共享一份定义|组合清晰|默认空集|检查七种展开|
|095|评测自带样本|连接网关|一次性断网|减少外部变量|便于复现|不测传输|另测 HTTP|
|096|宿主请求不经过服务发现|容器内自测|独立客户端|引入第三方调用路径|可单独退出|依赖只读文件|跟踪文件摘要|
|097|进程内调用缺失网络层|仅 ASGI|真实 HTTP|覆盖序列化与路由|发现通道差异|耗时增加|归一化审计|
|098|网关地址可变|宿主转发|服务名|由网络注册|调用与端口发布解耦|需共享网络|比较解析与端点|
|099|重建引起端点更换|固定 IP|重新解析|地址可能复用|不依赖子网|要重连|以容器 ID 判断替换|
|100|仅供本机|发布所有接口|回环动态端口|缩小访问范围|并行可用|地址不稳定|status 提供入口|
|101|多次实验并存|固定项目|随机名称|资源可归属|隔离清理|名字较长|保存运行编号|
|102|启动耗时可变|固定等待|健康加 HTTP|确认实际响应|降低竞态|探针覆盖有限|再做业务检查|
|103|声明可能未生效|只读配置|核查实际实例|引擎应用默认值|定位偏差|短任务难取进程|区分检查类型|
|104|编排迁移|另设权限|沿用加固策略|同等运行条件|减少漂移|挂载有差异|标注读写边界|
|105|任务结束即删除|容器可写层|具名卷|保存两轮文件|可重读|占本机空间|导出再清理|
|106|空卷初始属主不定|管理员写入|实测普通用户|验证部署身份|减少特例|驱动差异|检查目标目录属主|
|107|测试与成果寿命不同|永久留卷|临时卷与正式摘要分离|降低误删风险|可追溯|摘要不能恢复文件|保留本地导出|
|108|手工观察需要常驻|运行后全部关闭|区分 up 和 verify|使用意图不同|手动状态独立|仅一个手动项目|提供 down|
|109|当前无共享数据需求|Redis 或数据库|不增加服务|缺少业务契约|依赖少|状态易失|共享另行设计|
|110|两个 Python 进程|假定总额度|独立计数|内存隔离|模型清晰|总量可放大|记录同身份结果|
|111|每组仅三次|给出容量承诺|中位数与范围|样本很小|保留原始值|无尾延迟|另设计负载实验|
|112|将来跨节点|机械转换 YAML|分平台验证|探针和卷语义不同|避免误报|增加工作|后续验证调度与恢复|
|113|镜像早于工具|只记最新版本|分开标注提交|绑定文件影响行为|可还原实验|记录更多版本|PR 关联后续提交|

## Phase 3.6 · 自动化运维

### 调用层次

```mermaid
flowchart LR
  D[Developer] --> M[Makefile] --> O[Operations CLI]
  O --> S[Existing scripts] --> E[Docker and Compose]
  O --> P[Python and uv]
  S --> P
```

### 目标执行

```mermaid
flowchart TD
  A[解析目标] --> B{参数有效}
  B -->|是| C[按任务检查依赖] --> D{归属可验证或无需资源}
  D -->|是| E[执行并验证结果] --> F[汇总退出状态]
  B -->|否| G[诊断]
  D -->|否| G
  G --> F
```

### 预检范围

```mermaid
flowchart LR
  M[Make and Bash] --> A[doctor]
  A --> P[Python and uv] --> L[锁与双环境依赖]
  A --> D[Desktop context] --> C[Compose and Buildx] --> I[固定镜像身份]
  L --> R[缺项汇总]
  I --> R
```

### 手动启动

```mermaid
sequenceDiagram
  participant D as Developer
  participant M as Makefile
  participant O as Operations CLI
  participant S as Status Store
  participant C as Compose Manager
  participant E as Docker Engine
  participant G as Gateway
  participant H as Healthcheck
  D->>M: up-dual
  M->>O: up-dual
  O->>S: 加锁后核验并写入选择
  O->>C: 按 profiles 启动
  C->>E: 创建项目网络和容器
  E->>G: 启动
  H->>G: 检查就绪
  E-->>C: 状态和端口
  C-->>O: 合成契约结果
  O->>G: HTTP 探测
  O-->>D: 摘要与退出状态
```

### 管理状态

Creating 和 Removed 是过程节点。其余为项目聚合值。Docker 的 running、exited 等保留在单个服务的 state 中。

```mermaid
stateDiagram-v2
  [*] --> NOT_STARTED
  NOT_STARTED --> Creating
  Creating --> STARTING
  STARTING --> RUNNING
  STARTING --> HEALTHY
  RUNNING --> HEALTHY
  HEALTHY --> UNHEALTHY
  HEALTHY --> PARTIAL
  PARTIAL --> STOPPED
  STOPPED --> STALE
  HEALTHY --> Removed
  STALE --> Removed
  Removed --> NOT_STARTED
```

### 清理边界

```mermaid
flowchart TD
  A[选择候选] --> B{归属明确且不受保护}
  B -->|否| C[保留现场]
  B -->|是| D{字节码预览}
  D -->|是| E[只统计]
  D -->|否| F[限定范围清理] --> G[复核资源与路径]
```

### 进程互斥

```mermaid
flowchart LR
  L{取目录锁} -->|占用| W{仍在等待期}
  W -->|是| L
  W -->|否| X[返回冲突]
  L -->|成功| A[核对状态] --> B[按需原子写入] --> C[操作和异常清理] --> D[关闭描述符]
```

### 全量验收

```mermaid
flowchart TD
  A[Preflight per task] --> B[Quality checks] --> C[Python tests]
  C --> D[Docker validation] --> E[Compose validation]
  E --> F[Integration] --> G[Evaluation] --> H[Cleanup checks] --> I[Evidence]
```

各层按需做预检，doctor 可独立提前执行。图示为逻辑分组，隔离项目在各自任务结束时立即清理。

### ADR 114–138 运维决策

|编号|背景|替代方案|决定|理由|收益|局限|后续责任|
|---|---|---|---|---|---|---|---|
|ADR 114|Mac 已有命令工具|另装任务管理器|GNU Make|已有运行环境|降低首次准备成本|不同实现有差异|测试 3.81|
|ADR 115|独立命令分散|文档列长命令|统一目标|规则可发现|减少拼写错误|多一层入口|同步 help|
|ADR 116|状态分支多|嵌套 Make 条件|Python 分派|结构化异常易测|可注入故障|需要解释器|保持引导轻量|
|ADR 117|已有真实验收|重写 Docker 管理|复用历史模块|共享断言|保留历史口径|依赖模块接口|改接口时联测|
|ADR 118|误触默认目标|默认启动|显示帮助|无引擎也能查询|减少意外状态|需主动启动|检查默认输出|
|ADR 119|动作与文件同名|伪造时间戳|声明 .PHONY|始终执行操作|避免漏测|没有增量缓存|控制验收成本|
|ADR 120|本机 Make 较旧|升级工具|采用基础语法|降低平台门槛|直接可运行|不用新语法糖|新规则实机检查|
|ADR 121|诊断时环境未知|自动修复|只读预检|保留现场|避免隐性变更|缺项仍需准备|输出 missing|
|ADR 122|SDK 依赖较重|单虚拟环境|双环境|隔离 extra|默认路可独立验证|占用更多空间|双路检查锁|
|ADR 123|引擎未必在线|强制全量|离线和实机分层|反馈成本不同|开发可脱机|离线不证明集成|合并前跑实机|
|ADR 124|默认模式需轻量|默认双网关|up 选择 Native|依赖更少|便于起步|无 SDK 证据|单测增强路径|
|ADR 125|增强组合成本高|自动探测模式|显式 Hybrid 或 Dual|防止静默降级|范围可复现|需先关闭旧模式|验证冲突|
|ADR 126|宿主端口变动|固定 8000|从容器查询|避免冲突|地址可追溯|过期地址不可复用|重启后再查|
|ADR 127|进程先于应用就绪|只读 running|HTTP 加 Docker Health|观察两条路径|识别部分失败|无法证明推理质量|保留业务验证|
|ADR 128|日志可能含私有数据|原文直出|事件名计数|减少输出字段|可分享摘要|失去细节|审核新增事件|
|ADR 129|日志量无界|持续跟踪|最多 200 行|限制处理窗口|交互有界|看不到早期记录|注明窗口|
|ADR 130|多个底层工具|按字符串猜测|统一 CLI code|自动判断结果|失败可聚合|不能表达全部异常|附检查项|
|ADR 131|Make 会转换状态|只看最外层|记录 raw_exit|区分工具与调度器|便于定位|部分异常无原码|保留 JSON|
|ADR 132|反复执行启动|每次新开项目|同模式复核复用|保持容器身份|避免重复实例|异常不自动修复|先诊断后关闭|
|ADR 133|跨终端操作|仅禁止 make -j|目录 flock|进程间协调|避免双写|检出目录局部有效|限制等待|
|ADR 134|写入途中退出|直接覆盖记录|同目录替换|避免部分 JSON|读者看到完整记录|不保证服务已启动|用引擎复核|
|ADR 135|缓存选择易误判|直接删除|clean-dry-run|可先核对数量|减少误删|预览可能过期|删除前重新选取|
|ADR 136|共享 Docker 主机|全局释放|限定项目资源|不能影响其他工作|保留历史和缓存|磁盘可能增长|报告占用|
|ADR 137|提交与原始镜像不同|切换固定别名|临时构建独立验证|保留原始证据|可验证新源码|历史 Compose 需要原件|分别记录来源|
|ADR 138|未来 CI 复用|复制本机命令|分层 verify|保留一致任务语义|便于选择运行器|现有 CI 范围较窄|后续评估平台与预算|

## Phase 3.7 · 容器工程全景

### 35.1 Docker 大阶段总体架构图

```mermaid
flowchart LR
 D[Developer] --> M[Makefile] --> O[Operations] --> B[Docker Build]
 B --> I[Images] --> C[Docker Compose]
 C --> G[Gateway] --> E[Evidence]
 C --> V[Evaluation] --> E
```

### 35.2 Docker 镜像构建流程图

```mermaid
flowchart TD
 G[Git Source] --> C[Controlled context]
 D[Dockerfile] --> C
 U[uv.lock] --> C
 C --> B[BuildKit] --> M[Multi-stage]
 M --> N[Native]
 M --> H[Hybrid]
 M --> E[Evaluation]
```

### 35.3 镜像来源追溯图

```mermaid
flowchart LR
 C[Commit] --> T[Git Tree] --> F[Selected files]
 L[Dependency lock] --> F --> I[Input digest]
 C --> R[Versioned reference]
 I --> Q[Check labels]
 R --> ID[Image ID] --> Q --> V[Runtime verification] --> E[Evidence]
```

### 35.4 Current 与 Historical 工作流图

```mermaid
flowchart TD
 H[Clean HEAD] --> B[build-current] --> R[Local release] --> D[doctor-current]
 D --> V[verify-current] --> A[Current evidence]
 P[Phase 3.3 manifest] --> F[Fixed local images] --> K[doctor-historical]
 K --> W[verify-historical] --> Z[Historical comparison]
```

### 35.5 Fresh Clone 时序图

```mermaid
sequenceDiagram
 participant D as Developer
 participant G as Git
 participant M as Makefile
 participant U as uv
 participant P as Python Environment
 participant B as BuildKit
 participant E as Docker Engine
 participant C as Docker Compose
 participant S as Gateway
 participant A as Acceptance
 D->>G: Clone
 D->>M: setup-all
 M->>U: Sync locked
 U->>P: Prepare two environments
 D->>M: build-current
 M->>B: Stage verified inputs
 B->>E: Load three images
 D->>M: up-current-dual
 M->>C: Apply release
 C->>S: Start gateways via Engine
 S-->>M: Health response
 D->>M: down
 M->>C: Release manual project
 D->>M: verify-final
 M->>A: Run checks and independent builds
 A-->>D: Summary and exit status
```

### 35.6 五服务 Compose 拓扑图

```mermaid
flowchart LR
 H[Host loopback] --> N[Native Gateway]
 H --> Y[Hybrid Gateway]
 subgraph B[Gateway Network]
 I[Integration Client] --> N
 I --> Y
 end
 E[Evaluation] -->|write| V[(Named Volume)]
 V -->|read only| R[Evaluation Reader]
```

### 35.7 Host 与 Container 对照图

```mermaid
flowchart TD
 T[Synthetic contract] --> H[Host]
 T --> D[Container]
 H --> X[Stable fields]
 D --> X
 X --> V[Compare decisions and counters]
 V --> R[Parity record]
```

### 35.8 Evaluation 数据流图

```mermaid
flowchart LR
 S[Versioned dataset] --> I[Input checks] -->|allowed| M[Mock model] --> O[Output checks]
 I -->|blocked| A[Evaluation reports]
 O --> A --> V[(Results volume)] --> R[Reader] --> C[Comparison]
 H[Historical outcomes] --> C
```

### 35.9 Resource Lifecycle 状态机

```mermaid
stateDiagram-v2
 [*] --> Created
 Created --> Starting
 Starting --> Running
 Running --> Healthy
 Starting --> Partial
 Healthy --> Partial
 Partial --> Recovery
 Recovery --> Recreate
 Healthy --> Restart
 Healthy --> Recreate
 Restart --> Starting
 Recreate --> Created
 Healthy --> Stopping
 Partial --> Stopping
 Stopping --> Cleanup
 Cleanup --> CleanupFailed
 CleanupFailed --> Recovery
 Recovery --> Cleanup
 Cleanup --> [*]
```

### 35.10 Docker Final Acceptance Flow

```mermaid
flowchart TD
 P[Python preflight and quality] --> T[Tests and dataset] --> H[Host reproduction]
 H --> R[Runtime policy] --> I[Current identity] --> G[Hardened containers]
 G --> C[Compose and integration] --> V[Evaluation and volume cleanup]
 V --> B[Independent rebuild and comparison] --> E[Evidence and exit]
 F[Step or cleanup failure] --> X[Fail and record]
```

## Phase 3.7 · 决策与取舍

|编号|背景|备选|决策|理由|收益|局限|后果|
|---|---|---|---|---|---|---|---|
|ADR 139|分层验收各自成功|沿用单测结论|执行完整串联|组合才体现依赖|暴露跨层错误|耗时较长|保留轻量入口|
|ADR 140|开发目录已有状态|仅在原目录运行|独立 Git 克隆|验证初次初始化|发现隐式依赖|共享引擎|列明缓存边界|
|ADR 141|两代镜像并存|统一默认引用|显式选择流程|减少误用|新检出可用|命令增加|文档分别列出|
|ADR 142|历史固定身份|重建后回填|保留原清单|避免污染对照|结论可追踪|缺件无法复现|单列历史预检|
|ADR 143|需要定位产物|只记构建时间|保存发布记录|建立输入到输出关系|便于复核|记录可丢失|先查来源|
|ADR 144|引用可能漂移|按标签运行|核对 ID 和标签|验证实际对象|拒绝错配|依赖本机引擎|手动操作也检查|
|ADR 145|提交包含非构建文件|只看提交号|同时记输入摘要|区分变化范围|可解释复建|需维护文件选择|逐目标计算|
|ADR 146|文档不进镜像|跨提交沿用身份|新提交重打来源并复用缓存|准确记录作者版本|减少重复安装|仍需调用构建器|先 down 再更新|
|ADR 147|多个检出并存|共享 latest|加入提交前缀和批次|隔离引用|回收有边界|标签变长|保存全称|
|ADR 148|重复依赖下载|总是冷构建|保留缓存挂载|控制本机成本|加快复测|不同于空机器|标记缓存状态|
|ADR 149|引擎由多人共用|全局清空|对试验指定 no-cache|限制影响|保留他人状态|仍有挂载缓存|限定结论|
|ADR 150|镜像身份会变化|以 ID 判业务成败|分层报告|元数据也影响摘要|解释差异|不能证明逐字节相同|保留层对照|
|ADR 151|同锁多平台|仅比锁文件|对比实际包集合|平台选择有差别|看见安装结果|只覆盖清单|区分发行版和 Python|
|ADR 152|源码可能漏装|只比包|校验目标文件摘要|覆盖应用与配置|发现漏复制|未遍历整盘|说明文件范围|
|ADR 153|文件相同仍可表现不同|只看镜像|比对请求与评测|覆盖运行条件|验证契约|仅合成输入|保留失败样本编号|
|ADR 154|环境间存在差异|只验证容器|保留 Host 参照|分离环境因素|有对照组|主机也可能出错|结合固定期望|
|ADR 155|动态字段变化|逐字比响应|规范化约定字段|过滤时间等噪声|稳定判断|需维护字段表|仍比较决策|
|ADR 156|评测需要独立依赖|并入网关|单列 evaluation|隔离批处理|可独立验证|多一个目标|单独记录体积|
|ADR 157|同名产物组成变化|清单只写版本|清单绑定 ID|区分真实对象|可追溯|本地证明|关联批次|
|ADR 158|验收条目较多|仅文字结论|保存 JSON 矩阵|可逐项读取|便于下游使用|需维护路径|校验引用|
|ADR 159|构建上下文可能混杂|直接发送目录|独立暂存|限制输入|减少干扰|额外复制|退出清理|
|ADR 160|验证可能有残留|返回业务结果|清理纳入退出状态|避免污染后续|及时暴露问题|可能需要人工检查|失败留证|
|ADR 161|手动任务需连续运行|自动接管|锁和归属核对|避免误停|保护使用者|可能拒绝更新|提示先 down|
|ADR 162|仅有 ARM64 实测|推断多架构|注明实测平台|防止误用|明确适配范围|缺少 AMD64|后续单测平台|
|ADR 163|准备引入 CI|复制所有本机任务|列出运行器差距|明确依赖和成本|便于分层|尚未远端运行容器|后续独立立项|

## Phase 4.1 · 平台与持续集成

实线描述当前流程或分层原理，虚线表示规划或对照。CI 中尚未进行容器构建和交付。检查结论按事件及检出提交绑定。

### 35.1 Phase 4 总体架构图

```mermaid
flowchart LR
 D[Developer] --> Git --> GitHub --> A[GitHub Actions] --> P[Python CI]
 P -.计划.-> B[Docker Build] -.-> I[Integration Test] -.-> F[Artifact] -.-> R[Registry] -.-> Deployment
```

### 35.2 本地开发与远程 CI 对照图

```mermaid
flowchart TD
 M[macOS ARM64] --> G[Git Checkout]
 U[Linux AMD64 Runner] --> G
 G --> P[Python 3.12] --> uv --> Makefile --> O[Operations CLI] --> Test --> Evidence
```

### 35.3 平台识别流程图

```mermaid
flowchart LR
 OS[OS Detection] --> CPU[Architecture Detection] --> Runtime[Runtime Detection] --> CI[CI Detection] --> Caps[Capability Detection] --> Result
```

### 35.4 Host、Engine 与 Container 分层图

```mermaid
flowchart TD
 H[Physical Host] --> macOS --> D[Docker Desktop] --> V[Linux VM] --> E[Docker Engine] --> C[Container] --> P[Python Process]
 H -.原生对照.-> L[Linux Host] --> N[Native Engine] --> X[Linux Container]
```

### 35.5 GitHub Actions Workflow 时序图

```mermaid
sequenceDiagram
 Developer->>Git: push branch
 Git->>PR: update Pull Request
 PR->>Actions: pull_request
 Actions->>Runner: schedule Linux Job
 Runner->>Git: checkout
 Runner->>Python: setup 3.12
 Python->>uv: install pinned tool
 Runner->>Make: setup and verify
 Make->>uv: sync locked
 Make->>Tests: run project tests
 Tests-->>Make: results
 Make-->>Runner: exit status
 Runner-->>Actions: conclusion
 Actions-->>Checks: GitHub Checks
```

### 35.6 Python 依赖安装流程图

```mermaid
flowchart TD
 T[pyproject.toml] --> U[uv sync]
 L[uv.lock] --> U
 U --> M[Platform Markers] --> P[Python Version] --> W[Wheel]
 W --> D[Default Environment] --> V[Dependency Validation]
 W --> E[Enhanced Environment] --> V
```

### 35.7 Makefile 与 Operations CLI 架构图

```mermaid
flowchart LR
 M[Make Target] --> B[Bash Bootstrap] --> P[Python CLI]
 P --> E[Environment] --> C[Capability]
 P --> T[Task] --> X[Exit Code]
 T --> V[Evidence]
```

### 35.8 多架构构建原理图

```mermaid
flowchart TD
 B[Build Platform] --> T[Target Platform] --> A[ARM64]
 T -.计划.-> X[AMD64]
 A --> I[Base Image] --> W[Python Wheel] --> R[ARM64 image]
 X -.-> D[AMD64 image planned]
 R -.-> O[OCI Image Index planned]
 D -.-> O
```

### 35.9 CI 失败与恢复状态机

```mermaid
stateDiagram-v2
 [*] --> Pending
 Pending --> Queued
 Queued --> Running
 Running --> Success
 Running --> Failure
 Running --> Cancelled
 Running --> TimedOut
 Failure --> Fix
 Fix --> Rerun
 Cancelled --> Rerun
 TimedOut --> Fix
 Rerun --> Queued
 Success --> Verified
 Verified --> [*]
```

### 35.10 Phase 4.1 Final Acceptance Flow

```mermaid
flowchart LR
 B[Baseline] --> P[Platform Detection] --> Y[Python Validation] --> L[Linux Validation] --> R[Local Regression] --> M[Compatibility Matrix] --> G[GitHub Checks] --> Merge --> Cleanup
```

### 决策记录

|编号|背景|备选|决定|理由|收益|限制|后续影响|
|---|---|---|---|---|---|---|---|
|ADR 164|缺少迁移成本依据|直接改流水线|先复跑原入口|区分旧问题与新变化|有可对照样本|耗费机时|保留版本与耗时|
|ADR 165|目标系统不同|本地模拟|用 Ubuntu 实机|需真实包与文件系统|发现组合问题|依赖调度|记录执行机标签|
|ADR 166|Mac 有既存依赖|沿用本地目录|从独立检出安装|排除未提交输入|验证自举|仍共享主机|注明缓存状态|
|ADR 167|同一架构跨系统|只记 CPU|分别记录 OS 与 CPU|系统 ABI 不同|能定位 Wheel 问题|维度增加|按组合验收|
|ADR 168|名称有多种别名|保留原字符串比较|统一 arm64 和 amd64|减小误判|矩阵可聚合|需维护映射|加入未知值用例|
|ADR 169|VM 介于主机与容器|沿用主机信息|三层分别采样|内核与限额相异|正确解释资源|需额外取证|限制推断范围|
|ADR 170|系统支持不等于工具可用|仅查 uname|分离观察与预检|工具可能关闭|可解释缺项|多次调用有成本|为探测设超时|
|ADR 171|未识别平台|假定 Linux|保留 unknown 并拒绝必要预检|无法证明可运行|避免误报|新平台需接入|扩展前补测|
|ADR 172|Python 作业无 VM 要求|复用全量 doctor|独立 doctor-ci|不需要引擎|可离线检查|不覆盖容器|另行验收 Docker|
|ADR 173|SDK 依赖可选|仅测默认环境|单设增强环境|实际加载才能验证|独立定位问题|重复安装|控制运行频率|
|ADR 174|环境共享基础包|分别维护版本锁|同锁按 extra 同步|减少版本漂移|审查集中|锁变动影响两组|两端重验|
|ADR 175|锁可包含多种分发|只读元数据|禁构建并实装|文件未必匹配 ABI|暴露缺包|依赖索引可达|保留安装结论|
|ADR 176|Mac 系统 Shell 较旧|要求升级 Bash|保留 3.2 子集|降低安装门槛|同一引导入口|语法选择较少|两端检查|
|ADR 177|资源接口多样|堆积命令管道|Python 解析和降级|可对异常做单测|统一数据类型|要求解释器|保留轻量引导|
|ADR 178|已有操作习惯|另建命令体系|延用 Make|减少迁移成本|帮助集中|受旧版语法限制|逐目标预演|
|ADR 179|CI 易复制粘贴|另写一套步骤|复用已注册任务|本机可复现|减少偏差|任务可能重叠|统计重复时间|
|ADR 180|无常驻执行机要求|自托管|托管 Ubuntu|隔离每次检出|维护量较小|工具补丁会变|记录版本|
|ADR 181|引用可移动|仅用主版本|锁定 Action SHA|审查落在确定源码|版本可追踪|不能自动跟随修订|定期复核升级|
|ADR 182|检查只需读源码|沿用默认令牌|显式只读|缩小工作流权限|无发布职责|不能写回仓库|另设交付流程|
|ADR 183|任务可能等待网络|不设期限|限制作业时间|控制占用|失败可定位|过短会误中止|依据样本复核|
|ADR 184|PR 有测试合并提交|只保存头提交|记录两端及检出|实际树可能不同|可追踪证据|需要日志字段|合并后再核实|
|ADR 185|基础索引支持双架构|立即发布|先验证单平台应用|还缺目标运行证据|减少误标|暂缺双平台|4.3 补构建|
|ADR 186|容器共用内核|外推整机能力|单列 ARM 容器|未覆盖主机工具链|明确支持边界|需要后续机器|原生列留待实测|
|ADR 187|手工汇总容易偏移|只写结论|结构化逐项证据|能核对命令和限制|便于机器解析|字段需维护|校验状态和条数|
|ADR 188|尚无交付授权和验收|检查后直接发布|只读兼容性作业|发布涉及独立权限|避免外部副作用|没有可分发镜像|另行评审发布流程|

## Phase 4.2 · 持续集成与决策

[作业依赖、解释器隔离与证据时序](python-ci-architecture.md) · [失败状态机及评测](python-quality-gates.md)

```mermaid
flowchart LR
 A[Base] --> C[PR 临时检出]
 B[Head] --> C
 C --> D[验收作业及摘要]
 D --> E[核验最新提交及审核]
 E --> F[Merge Commit]
 F --> G[主线独立运行]
```

|编号|背景|备选|决定|理由|收益|限制|后续影响|
|---|---|---|---|---|---|---|---|
|ADR 189|两套工作流重复安装|沿用两个独立结论|同提交复用一张作业图|明确依赖|减少重复入口|检查名变化|审阅新 Checks|
|ADR 190|本地需要快速反馈|每次跑全量|先跑三组工程测试|默认依赖足够|快速定位|不覆盖 SDK|合并前 Full|
|ADR 191|默认可能误用增强依赖|只跑增强|单独运行默认套件|隔离解释器|及早发现缺包|多一次准备|检查默认包可见性|
|ADR 192|数量相同也可能漏测|只比较数量|比较默认 nodeid 摘要|覆盖身份差异|少传敏感参数|不能发现内部改写|结合下限与评审|
|ADR 193|缓存可能复用字节码|依靠时间戳|强制 compileall|等长同秒改写已复现|拒绝无效源码|重编开销|保留回归测试|
|ADR 194|前置跳过|沿用默认依赖条件|显式汇总所有状态|防止无结果放行|失败可见|整次取消可能没有汇总|再验 run|
|ADR 195|回执可能过期|只看 success|绑定提交与运行尝试|避免复用旧证据|明确测量来源|局部重跑会混用|优先完整复跑|
|ADR 196|历史报告可重复|仅比旧数据|重新评测逐条比较|捕获新回退|同口径验证|仅适用 v1|版本变更单独审查|
|ADR 197|运行证据含上下文|上传完整目录|最小回执和聚合统计|减少无关数据|可审阅来源|细节需本机复现|给出命令|
|ADR 198|取消时资源占用|取消所有 ref|仅新 PR 替代旧运行|主线保留独立证据|减少过时任务|短时并发可能重叠|观察等待成本|
|ADR 199|Runner 可能卡住|无限重试|限制各 job 时长|避免持续消耗|产生明确结论|慢网络可能中断|定位首个失败|
|ADR 200|尚未验证制品管理|跨作业复用环境|各 job 独立同步|避免继承状态|证明自举|重复下载|4.5 评估缓存|

## Phase 4.3 · 镜像构建决策

见 [实际构建图](docker-image-build-ci.md) 与 [镜像契约](docker-image-verification.md)。

|编号|背景|备选|决定|证据与收益|代价|回退或后续|
|---|---|---|---|---|---|---|
|ADR 201|三目标共享基础镜像|独立矩阵|串行同一 job|同机双轮可检查本地 ID|首错停止|并行前先测重复成本|
|ADR 202|旧工具固定 Mac|放宽旧平台门|独立 Linux 入口|历史分支无需迁移|两条路径|共享输入和比较函数|
|ADR 203|可复验构建|复制整个目录|按提交暂存|文件与摘要逐项对应|新增文件需审查|同步 Build 和 .dockerignore|
|ADR 204|无交付需求|临时 Registry|仅 load|无需发布权限|跨 job 不共享|4.5 单独设计|
|ADR 205|上游身份|仅看绿色|传递已核对的 tree 和 attempt|拒绝旧结果|需整轮重跑|保留 Python 独立诊断|
|ADR 206|真实镜像检查|只读标签|禁网探针|得到实际包清单|增加导入耗时|HTTP 留到 4.4|
|ADR 207|验证复建|只比较 ID|来源、文件、依赖、配置分层|能分辨导出差异|不能证明冷构建|后续独立节点复验|
|ADR 208|避免漏跑|依赖 UI 总灯|无检出总 gate|显式拒绝缺少的目标|新增短作业|规则强制另行评审|
|ADR 209|证据与成本|保存整份日志|选定 JSON 和摘要|可追溯实际作业|故障细节需现场核查|保留 Actions 链接|

## Phase 4.4 容器集成决策

[当前架构和工作流](docker-container-integration-ci.md) · [运行契约](container-integration-contracts.md) · [测量依据](phase-4.4-report.md)

|决策|背景|备选方案|采用方案与依据|收益|代价及后果|回退路径|
|---|---|---|---|---|---|---|
|ADR 210|作业间本地存储不共享|独立重建|同一 job 复用本机加载结果|避免传输与二次来源|Docker 作业串行变长|独立重建并重新验源|
|ADR 211|两轮结果需要具体消费者|保留第一轮|比较通过后持有第二轮|可追溯退出顺序|同时保留三个引用|恢复独立构建诊断|
|ADR 212|批任务来源带架构|固定 aarch64|从已验证平台映射架构|原生 AMD64 可用|新增架构需显式适配|限制到已验证平台|
|ADR 213|历史 Compose 固定引用|复制整份 YAML|只覆盖 image 并校验有效配置|保留策略与 profile|渲染需兼容假值省略|撤销覆盖并只跑历史|
|ADR 214|宿主也执行增强请求|只在容器装 SDK|选择锁定的增强解释器|三路均能实测|安装时间增加|保留 Python 专项独立诊断|
|ADR 215|进程启动与可访问有间隔|固定睡眠|分阶段轮询并检测早退|可定位具体延迟|需额外 inspect|退回受管路径诊断|
|ADR 216|单端响应可能掩盖配置差异|只测健康|宿主、回环、内部和历史摘要对照|发现语义与路由偏差|需隔离额度窗口|独立运行原有契约套件|
|ADR 217|复现需跨任务保留产物|只看退出码|断网写、只读复核、普通 down 再读|可查覆盖或误删|卷留到尾部|保留原独立评测流程|
|ADR 218|故障与收尾可能同时失败|以最后错误覆盖|保留首因并记录清理错误|诊断能追溯|争议资源需人工核对|停止新建并核查双标签|
|ADR 219|私库运行耗时有限|多作业并行重建|单作业 40 分钟上限加分段期限|无需跨机传递|硬取消可能截断清理|根据实测重新评审上限|
|ADR 220|镜像成功不代表已运行|单个成功布尔值|联合回执加无检出独立核对|拒绝缺失与跨轮结果|旧输出不再满足总门|成对撤回生产与消费变更|
|ADR 221|完整日志可能含私有字段|存全部原始输出|只归档指定观测与校验清单|可离线重核|不能恢复任意原始细节|修订投影后重做受控实验|

## Phase 4.5 依赖缓存与构建证据

|决策|背景与备选|选择依据与收益|代价与后果|回退|
|---|---|---|---|---|
|ADR 222|全量 uv 目录可能带工程信息|按锁仅传两项公开 wheel，可重算摘要|覆盖有限，仍需同步|关闭 wheel 预热并复验原安装|
|ADR 223|基础分支缓存可能对 PR 可读|限定仓库 ID、事件、分支和精确键，内容按可读处理|跨分支收益降低|scope 统一 off|
|ADR 224|默认驱动能力依赖宿主|托管环境用固定 docker-container 驱动与独立实例，保留本机路径|引入启动耗时和清理责任|切回本机同款构建路径|
|ADR 225|完整导出可能含项目层和锁|四文件上下文仅取依赖目标的 OCI 数据，复现锁文件问题后隔离临时目录|额外导出与摘要校验|关闭外部层输入输出|
|ADR 226|多作业写键易竞争|仅 Docker 作业在未命中且报告上传后保存，读写顺序可追溯|无法给本次 Python 作业预热|暂停保存并查实际对象|
|ADR 227|服务不可用时可冷建或停止|只在干净未命中时完整重建，损坏与硬失败可见|可用性让位于确定性|修复后完整重跑|
|ADR 228|散装作业输出易混用|单包八文件，按事件留存三、七、一天，下载边界清晰|过期不能下载原包|保留脱敏实验并重新运行|
|ADR 229|仅有 ZIP 摘要难辨错轮|外部清单摘要和传输摘要绑定仓库、提交与尝试|依赖受信工作流，未签名|不一致即暂停合并|
|ADR 230|生产者自验无法确认可下载|新 Runner 按 ID 验证数据和业务，Mac 二次复核|增加作业和维护历史契约|下载异常时诊断再完整重跑|
|ADR 231|前置跳过可能遗漏结果|最终门比对三方回执和必需作业，失败关闭|部分重跑可能缺新回执|完整重跑，不删质量门|
|ADR 232|速度与成本难拆分|同树新作业配对，记录真实字节和墙钟|单对观测不能做因果推断|限制试验范围，按需关闭|
|ADR 233|整体回退可能丢失证据能力|分离缓存开关和证据门，保留旧流程契约|关闭缓存仍需制品服务|通过修复 PR 恢复稳定版本，保留历史记录|

## Phase 4.6 版本与隔离交付决策

工程路径、八幅图及验收范围从[交付架构](automated-delivery.md)进入。

|决策|背景与备选|选择与理由|代价与失败处理|
|---|---|---|---|
|ADR 234|运行镜像不安装项目，动态查包不可依赖|pyproject 为来源，校验应用常量|投影需维护，错位阻止构建|
|ADR 235|版本别名可能冲突|限定正整数 rc 和三段版本，数字排序|拒绝其他格式，扩展前补迁移测试|
|ADR 236|重新解析依赖需要索引|冻结预览只改根项目，再让 uv 离线确认|根结构变化时停止并复核差异|
|ADR 237|常规 CI 会清理第二轮镜像|单独保留候选构建对象至消费结束|增加构建耗时，原 CI 保持独立|
|ADR 238|Desktop 的 localhost 语义不同|宿主回环传输，完整读回 blob|增加临时磁盘，超限停止|
|ADR 239|引擎 ID 与分发摘要不等价|核对 config、层及重构清单|格式变化拒绝，重新冻结后再验|
|ADR 240|现有私库缺少可信审核通道|回环许可与真实包写入分离|无法直接发布，另行审核权限|
|ADR 241|私库不证明包可见性|固定三包计划，未知时阻断|另查包关联和访问控制|
|ADR 242|三包不能一起原子写入|按对象核对，完整集才可选择|局部失败保留旧集，冲突停止|
|ADR 243|并发与中断可能破坏选择|目录锁、隔离实例和原子替换|跨机无共享锁，重启后重新演练|
|ADR 244|单组件恢复可能混用|按整组恢复并用真实 API 与评测确认|串行有停机，失败保留原始状态|
|ADR 245|制品到期后不能靠临时链接|归档脱敏观测，另存最终主线回执|无法重拉旧镜像，未来须另设长期存储|
|ADR 246|两份有效报告可能互相冲突|独立复核作业验证交付 B 组与第二轮三目标|按目标比较内容，单独验证各自镜像身份|
|ADR 247|历史数据可用期不同|早期快照固定摘要，后续复用验证器，本轮归档可重算的结构化输入|历史结果无实时准入效力|
|ADR 248|PR 与主线提交不同|最终门消费同一尝试的联合回执，合并后重新检查 push|需要额外主线运行时间|

[完整作业图和复验方法](ci-cd-acceptance.md)
|ADR 249|避免接触既有集群|临时 kubeconfig、独立回环 API 与专用网络|实验结束后重建|
|ADR 250|Docker 与 CRI 镜像标识层次不同|使用 ARM64 配置摘要核对导入|另保留源镜像 ID|
|ADR 251|控制面就绪与服务连通存在间隔|独立客户端检查 DNS 和响应，健康请求有限重试|不重放对话|

[集群流程图](kubernetes-local.md)

## 双网关工作负载

|决策|背景|选择|代价|
|---|---|---|---|
|ADR 252|日常开发与破坏性复验的生命周期不同|常驻与演练各用专用 kind 节点、网络和独立配置|并行时消耗额外内存|
|ADR 253|模式差异需控制在局部|共用 base，按模式叠加参数，使用带哈希名的不可变配置|需管理旧配置，当前仅两档|
|ADR 254|应用成功仍可能业务失败|同镜像切档失败时核对归属并补偿，连接重试限发送前|跨版本恢复单独设计|

[双网关部署关系与操作边界](kubernetes-workloads.md)

## 滚动更新与恢复

|决策|背景|选择|代价|
|---|---|---|---|
|ADR 255|同应用需区分版本流量|临时派生镜像加响应标记，核对导入摘要与运行时身份|无实际业务协议差异|
|ADR 256|就绪失败需保留旧服务|双副本、一个增量名额、记录修订号并由运行器驱动回退|需要额外调度空间和可用控制面|
|ADR 257|观察请求级中断|新连接、无重试、按操作分别采集原始时序|存在采样盲区|

[验收流程与边界](kubernetes-reliability.md)

## 资源与交付联合验收

|决策|背景|选择|代价|
|---|---|---|---|
|ADR 258|减少重复准备|一次新建集群贯穿四项验收，固定工具与平台镜像复用|需严格控制各项实验的顺序|
|ADR 259|观察 HPA 控制环|启用期间省略固定副本数，匹配指标、控制器事件和业务端点|需要等待真实指标预热与缩容|
|ADR 260|入口与隔离需可验证|ClusterIP 入口、两个测试域名、独立访客对照|无公网接入或外部证书验证|
|ADR 261|避免混淆发布与资源恢复|先确认 Helm 回退关闭 HPA，再按 Deployment 修订执行恢复演练|两套修订须独立核验|

[流程图与复验入口](kubernetes-platform.md)

## Phase 6 观测与性能实验

|决策|问题|处理|代价|
|---|---|---|---|
|ADR 262|如何覆盖认证失败与提前返回|在现有聊天入口计时，在决策事件计数|每进程独立，需要单 Worker|
|ADR 263|如何避免把压测混入开发集群|独立 Compose 项目，单独的负载容器与临时密钥|结果仅代表本机容器网络|
|ADR 264|如何发现看板配置失效|读取已加载面板，经 Grafana 数据源逐条查询，与客户端和采集增量交叉检查|增加冷启动等待时间|
|ADR 265|如何同时观察短突发和长期变化|原始客户端纳秒样本与服务端直方图并存|两个分位数口径不能直接互换|

[拓扑与操作](observability.md) · [实验报告](phase-6-report.md)

## Phase 7 模型后端决策

|决策|问题|选择|代价|
|---|---|---|---|
|ADR 266|如何避免默认请求产生费用|服务端启用且请求模型匹配，Mock 保持默认|调用方需显式传模型|
|ADR 267|怎样保证跨片段规则一致|完整接收后审核，再生成 SSE|首个客户端正文需等待完整回复|
|ADR 268|并发请求怎样共享预算|SQLite 写事务内预留，按真实用量估算结算|适合单机持久账本，结果不明占用额度|
|ADR 269|如何控制重复扣费|仅对建立连接失败额外尝试一次，付费验收无重试|部分瞬时失败直接返回|
|ADR 270|如何复验而不持续付费|两次实付单独存档，回归使用可控模拟服务|不能证明上游今后可用或样本有代表性|

[接入拓扑及契约](deepseek.md) · [证据口径](phase-7-report.md)
