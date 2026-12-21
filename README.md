![SecureLLM-Infra-Lab · 大模型安全网关与云原生工程实验室](docs/media/securellm.svg)

<div align="center">

**中文**　[English](README.en.md)　 · 　**[快速开始](#快速开始)**　 · 　[功能一览](#功能一览)　 · 　[实验结果](#实验结果)　 · 　[文档](docs/README.md)　 [![CI](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/workflows/ci.yml)

</div>

**SecureLLM-Infra-Lab** 是一个用 FastAPI 构建的大模型安全网关。它在请求发出前核验身份、检查额度并处理敏感信息，在回复返回前再次审核内容。

## 模型到底看到了什么？

两条请求都返回了 `200`，但只有一条原样到达模型。试试本地 Mock 回显，直接对照 `POST /v1/chat/completions` 的输入和模型收到的消息。

![本机演示结果。普通消息放行，邮箱替换为 EMAIL，教学标记触发 403 且模型调用为零](docs/media/gateway.png)

<details>
<summary><strong>逐条查看放行、脱敏与拦截结果</strong></summary>

- **放行**　`hello` 得到 `Mock: hello`。请求经过输入和输出检查，模型调用一次。
- **脱敏**　`demo@example.com` 也返回 `200`，但模型收到的已经是 `[EMAIL]`。只看状态码会漏掉这个区别。
- **拦截**　教学标记 `[DEMO_BLOCK]` 触发输入规则。客户端收到 `403`，模型调用次数为 **0**。

[查看演示代码](docs/demo/report.py) · [跟着五分钟演示复现](docs/demo/README.md) · [查看逐步请求时序](docs/system-design.md)

</details>

## 快速开始

准备 **Python 3.12** 和 [uv](https://docs.astral.sh/uv/)，在仓库根目录运行以下两条命令。首次安装需要访问依赖源或已有完整缓存。演示可以离线运行，无需 Docker、GPU、模型权重或 API 密钥。

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -B -m docs.demo.report
```

脚本在进程内调用真实的 FastAPI 路由，核对响应、审计决策和模型调用次数。成功后用浏览器打开两份本地报告。

| 文件 | 你能看到什么 |
| --- | --- |
| `artifacts/demo/gateway.html` | 刚刚执行的三条请求。对照输入、策略动作、调用次数和最终回复。 |
| `artifacts/demo/latency.html` | 从归档样本重新计算的延迟对比。该命令不会启动新一轮压测。 |

<details>
<summary><strong>想看实际请求体，或通过本机端口测试？</strong></summary>

下面是第二条合成消息的请求体。演示脚本自动创建临时身份并在请求头中完成认证。

```json
{
  "messages": [
    {"role": "user", "content": "demo@example.com"}
  ]
}
```

在响应的 `choices[0].message.content` 中可以读到 `Mock: [EMAIL]`。在 macOS 上运行 `.venv/bin/python -m tests.live_access` 可进一步验证真实回环端口。常驻服务需要有效的身份注册配置，空白的 `.env.example` 仅作模板。

[API 与环境变量](REFERENCE.md) · [身份配置](docs/authentication.md) · [本机排障](docs/troubleshooting.md)

</details>

## 功能一览

| 想解决的问题 | 项目提供的能力 | 关键组件 |
| --- | --- | --- |
| [应用怎样接入模型？](#模型服务) | 统一聊天接口、可替换的模型后端、云端调用、审核后流式响应 | FastAPI、HTTPX、DeepSeek |
| [谁能调用，哪些内容能通过？](#访问控制与内容安全) | 身份认证、滑动窗口限流、输入与输出检查、增强规则 | API Key、Native、NeMo Guardrails |
| [如何控制费用和资源占用？](#用量与资源管理) | Token 分类统计、预算预留与结算、CPU 和内存配额 | SQLite、Redis、Kubernetes |
| [如何部署、扩容和回退？](#构建与部署) | 三种镜像、多服务编排、持续集成、集群部署和恢复 | Docker、GitHub Actions、Helm、HPA |
| [怎么定位拦截或响应变慢？](#审计与监控) | 按请求追踪决策、聚合指标、可视化看板、告警与性能采样 | JSON Lines、Prometheus、Grafana |
| [怎样证明新规则有效？](#自动化评测) | 同一数据集对照两种模式，逐条核对动作、返回内容和模型调用 | pytest、评测程序、版本化样本 |

[五分钟演示](docs/demo/README.md) · [架构与请求时序](docs/system-design.md) · [API 与命令参考](REFERENCE.md) · [实验索引](experiments/README.md) · [文档中心](docs/README.md)

| 要验证什么 | 实验入口 | 看什么结果 |
| --- | --- | --- |
| 邮箱会被发送给模型吗？ | [三条请求](#模型到底看到了什么) | 比较状态码、模型输入与调用次数。 |
| 24 次并发重试会重复扣费吗？ | [Redis 共享账本](docs/distributed-quota.md) | 在四个副本上核对一次成功、23 次重复拒绝和一笔费用。 |
| 网关与本地推理服务如何互信？ | [ModelShield 接入](docs/modelshield.md) | 在双网关模式下检查双向 TLS、指定副本和绑定请求正文的一次性授权。 |

[三仓学习路线](docs/three-projects.md) · [共享额度演练](.github/workflows/shared-quota.yml) · [跨主机恢复](.github/workflows/node-recovery.yml)



<details>
<summary><strong>深入了解模型接口、内容策略与共享预算</strong></summary>

## 模型服务

应用只需要知道一个聊天地址。FastAPI 接收请求，Pydantic 校验消息，网关将处理过的对话交给选定的后端，再把审核通过的回答送回应用。接口支持文本对话和单个候选回答。

| 方法与路径 | 用途 | 使用时要注意 |
| --- | --- | --- |
| `POST /v1/chat/completions` | 提交本轮消息与所需历史，获取回答 | 需要 Bearer 凭据。支持 1–32 条消息，最后一条必须来自用户。 |
| `GET /health` | 检查服务进程能否应答 | 返回正常不能证明聊天认证、策略或上游模型可用。 |
| `GET /docs` | 用 Swagger UI 浏览参数和响应结构 | 试用聊天接口仍要满足相同的认证要求。 |
| `GET /openapi.json` | 获取当前实例的机器可读接口定义 | 可用于核对这个实例支持的模型与参数。 |
| `GET /metrics` | 向 Prometheus 提供指标 | 默认关闭，设置 `SECURELLM_METRICS=1` 才注册。仅供可信网络采集。 |

### 选择后端和响应方式

| 后端 | 何时使用 | 响应与费用 |
| --- | --- | --- |
| **Mock** | 第一次运行、调试规则、自动化回归。未指定模型时默认使用。 | 回显处理后的最后一条用户消息。仅支持普通 JSON，无云端调用费。 |
| **模拟上游** | 在 Compose 或 kind 中复现上游限速、流式分片与用量结算。 | 独立的测试服务模拟协议，不使用真实密钥。 |
| **[ModelShield](docs/modelshield.md)** | 显式启用后选择 `modelshield-local`，接入已验证的本地 GGUF。 | 非流式 JSON。失败时不会自动切换到云端。 |
| **DeepSeek** | 服务端配置一个云端模型，客户端显式选择它。历史实测使用 Flash。 | 支持普通 JSON 或审核后 SSE。上下文会外发，调用可能计费。 |

**云端故障时怎么处理？** 网关限制上游并发，设置超时，连续失败后暂时停止发送新请求。普通服务仅在建立连接失败时额外尝试一次。已发送的请求如果只是读取超时，上游可能已经完成生成，直接重发会带来重复计费风险。[异常与恢复测试](tests/test_deepseek.py)

**为什么流式回答需要等待？** 一段需要脱敏的文本可能被切在两个片段里。网关先收齐完整回答，检查通过后再以服务器发送事件（SSE）分段交付。这样能在首段发出前完成审核，代价是用户不能边生成边阅读。上游首段耗时和用户看到第一个字的耗时应分开测量。

[模型接口](app/adapters.py) · [请求约束](app/schemas.py) · [云端接入手册](docs/deepseek.md) · [流式协议处理](app/deepseek_protocol.py) · [模拟服务](scripts/ops/deepseek_fixture.py)

## 访问控制与内容安全

一条消息可能在模型调用前终止，也可能在生成后才被拒绝。沿着这条路径，可以定位每个决策由谁负责。

| 处理顺序 | 网关的行为 | 源码 |
| --- | --- | --- |
| ① 身份认证 | 分配请求 ID，验证 API Key 并识别调用方。认证失败返回 `401`。 | [请求上下文](app/observability/request_context.py) · [认证](app/access/authentication.py) |
| ② 请求限流 | 按身份维护滑动时间窗口。默认每个身份在最近 60 秒最多准入 60 次，超额返回 `429`。 | [滑动窗口](app/access/rate_limiter.py) |
| ③ 输入检查 | 校验请求格式，检查本次提交的每一条消息，包括对话历史。按规则放行、替换或拒绝。 | [输入检查](app/security/input_guard.py) |
| ④ 模型调用 | 只把通过检查的消息交给模型。云端路径还会检查预算和可用性。 | [聊天路由](app/factory.py) · [云端适配器](app/deepseek.py) |
| ⑤ 输出检查 | 对新生成的回答重新应用输出规则。检查服务异常时返回 `503`，不交付未经审核的文本。 | [输出检查](app/security/output_guard.py) · [检查管线](app/security/pipeline.py) |

### 同样是 403，费用可能不同

| 发生了什么 | 客户端收到的错误码 | 生成是否发生 |
| --- | --- | --- |
| 输入命中拒绝规则 | `input_policy_blocked` | 没有。请求在网关内结束。 |
| 输入合规，但模型生成的内容命中输出拒绝规则 | `output_policy_blocked` | 已发生。即使用户没看到回答，云端也可能已经计费。 |

**怎样单独验证输出脱敏？** 让用户只问“请给出示例联系方式”，再让测试后端生成 `demo@example.com`。如果用户最终看到的是 `[EMAIL]`，就能把这次替换定位到输出检查。单看一个回显示例，无法区分输入和输出检查的作用。[输出测试](tests/test_output_guard.py) · [跨片段审核实验](docs/phase-7-report.md)

### Native 与 Hybrid 有什么区别？

- **Native** 使用[版本化策略](config/security.yaml)与[原生规则](app/security/policies.py)，按配置执行 `ALLOW`、`MASK`、`BLOCK`。拒绝优先于替换。
- **Hybrid** 保留原生处理，再由 [NVIDIA NeMo Guardrails](docs/nemo-guardrails.md) 在本地检查处理后的最后一条用户消息和最终回复，可以追加拒绝。NeMo 在这里负责检查，回答由所选模型生成。
- **检查模式和模型后端可以独立选择。** 固定 Mock，只切换 Native 和 Hybrid，就能比较增加一层检查带来的行为与延迟变化。

> **规则覆盖范围**　内置样例识别指定 `example.com`、`example.org`、`example.net` 邮箱，以及约定格式的虚构客户编号和私有编号。请仅使用合成数据。真实个人信息可能不匹配这些规则，启用云端前还须确认数据允许外发。

<details>
<summary><strong>接口返回错误时，从哪里查起？</strong></summary>

| 现象 | 优先检查 |
| --- | --- |
| `401` 或 `429` | [访问身份](docs/authentication.md)是否有效，该调用方的[请求窗口](docs/rate-limiting.md)是否已满。 |
| `400` 或 `422` | JSON、消息角色、消息长度、模型选择及流式选项。默认 Mock 不接受 `stream: true`。 |
| `403` | 查看 `error.code` 和对应请求的审计阶段，区分输入与输出。 |
| `502`、`503` 或 `504` | 区分后端错误、检查不可用、预算不足、上游暂不可用及超时。结果未知时先核对用量，避免重复付费。 |

</details>

## 用量与资源管理

如果两个调用方都发送了十条请求，一个每次只问一句，另一个每次都带着长对话，那么它们占用的请求额度可能相同，费用却不同。项目分别管理调用频率、模型用量和计算资源。

| 管什么 | 如何处理 | 适用范围 |
| --- | --- | --- |
| 请求数 | 滑动窗口按身份记录准入时间。请求一旦准入，即使后续被策略拒绝，也不退还这次额度。 | 状态保存在进程内。可选 Redis 后端支持跨副本共享。 |
| Token 与费用 | 按缓存命中输入、未命中输入和输出区分用量，使用项目记录的费率估算金额。 | 真实计费以供应商账单为准。本地估计不能保证实际扣费上限。 |
| 并发预算 | 发往云端前通过本地 SQLite 或共享 Redis 预留额度，收到有效用量后结算。明确未发出或被拒绝时释放，结果不明时保留待核对。 | 同一账本可协调预留。独立数据库、其他设备和其他客户端的消费不在其中。 |
| CPU 与内存 | Pod 声明资源请求和上限，命名空间设置默认值与总配额。HPA 按 CPU 利用率调整副本数。 | 本地集群参数用于观察控制过程，不能直接作为生产容量规划依据。 |

[预算实现](app/budget.py) · [预算与异常处理](docs/deepseek.md) · [资源配额](deploy/kubernetes/autoscaling/budget.yaml) · [伸缩策略](deploy/helm/securellm/templates/hpa.yaml)

</details>

<details>
<summary><strong>查看部署、监控与自动化评测</strong></summary>

## 构建与部署

从改动一条规则到验证新版本，项目分开检查应用行为、镜像内容和运行中的服务。

| 步骤 | 验证内容 | 操作入口 |
| --- | --- | --- |
| Docker 打包 | 多阶段构建 `native` 基础网关、`hybrid` 增强网关和 `evaluation` 离线评测三个镜像目标。核验运行身份、文件系统和资源约束。 | [Dockerfile](Dockerfile) · [运行安全](docs/docker-runtime-security.md) |
| Compose 联调 | 同时运行两种网关，从客户端核对业务响应，单独运行评测任务。 | [服务定义](compose.yaml) · [从干净检出构建](docs/docker-fresh-clone.md) |
| GitHub Actions 验收 | 检查依赖锁、Ruff、默认与增强测试。三种镜像各构建两轮，执行容器集成，再由独立任务下载制品并核对提交、摘要与业务结果。 | [CI 工作流](.github/workflows/ci.yml) · [构建证据](docs/ci-artifacts-and-evidence.md) |
| 发布与回退 | 在本机隔离的回环镜像仓库演练审批、版本交付和回退。外部镜像发布保持关闭。 | [交付流程](docs/automated-delivery.md) · [回退手册](docs/rollback-runbook.md) |
| Kubernetes 运行 | 在单节点 kind 集群检查服务发现、配置变更、滚动升级、未就绪版本恢复、Pod 替换和 CPU 自动伸缩。 | [工作负载](docs/kubernetes-workloads.md) · [集群验收](docs/kubernetes-platform.md) |

**托管 CI 和本机集群各自验收。** GitHub Actions 检查代码、镜像与交付证据。完整的 kind 集群、监控和模拟上游演练在兼容的本机运行。合并代码不会自动部署到你的开发集群。

<details>
<summary><strong>展开 Kubernetes 组件分工与流量路径</strong></summary>

- **工作负载**　kind 在 Docker 中运行本地节点。Deployment 管理更新与 ReplicaSet，后者维持所需 Pod 数量。启动、存活和就绪探针分别处理初始化、运行状态和接收流量的条件。
- **流量**　实验客户端可通过 Service 和集群 DNS 访问网关。另一路经 Traefik 和 Ingress 按主机名分流，NetworkPolicy 约束直连范围。[路由清单](deploy/helm/securellm/templates/routing.yaml)
- **配置**　Namespace 划分实验空间，ConfigMap 存放普通配置，Secret 引用指向独立的临时身份。Kustomize 组合基础、模式和环境差异，Helm 管理版本安装、升级与回退。[分层配置](deploy/kubernetes/overlays/) · [Helm Chart](deploy/helm/securellm/)
- **弹性**　Metrics Server 提供资源指标，HPA 调整 Native 副本数。实验将 CPU 请求设为 100m，目标为 30%，即每副本约 30m。扩缩范围为 1–3 个副本。

</details>

## 审计与监控

同一句“助手没有回答”，可能对应三种不同的现场。用下面三条线索区分问题。

| 想查什么 | 从哪里看 | 怎么判断 |
| --- | --- | --- |
| 这一条请求停在了哪里？ | [JSON Lines 审计事件](docs/audit-logging.md) | 用响应中的 `X-Request-ID` 关联同一请求的认证结果、策略版本、检查阶段、动作和耗时。审计记录省略聊天正文和凭据。 |
| 整体失败率是否升高？ | [Prometheus 采集](deploy/observability/prometheus.yml)与[告警规则](deploy/observability/rules.yml) | 对照聊天请求计数、4xx、5xx 和策略命中。一次请求可能贡献多次策略决策，命中次数不能直接当作请求数。 |
| 哪种模式在高并发下变慢了？ | [Grafana 看板](deploy/observability/dashboard.json)与[采样客户端](scripts/ops/obs_probe.py) | 固定并发档，比较两种模式的 P95、吞吐、在途请求、CPU 和常驻内存，再核对原始样本。 |

看板按时间窗口从服务端直方图估算 P95。客户端则对包含网络传输和读取响应在内的耗时排序。两组数据的测量边界不同，不能直接相减来估算网络开销。[启动看板与复测](docs/observability.md) · [指标实现](app/observability/metrics.py)

## 自动化评测

上线一条新规则前，怎样确认它拦住了目标内容，又没有误伤正常请求？

1. **先写预期。** [合成数据集](datasets/security/v1/README.md)分为放行、脱敏、拒绝三类，每类 20 条，输入与输出各 10 条。每条都有独立的样本 ID 和预期动作。
2. **用同一批样本跑两套规则。** [评测执行器](evaluation/runner.py)通过应用接口记录 HTTP 状态、检查动作和模型调用情况。脱敏样本还核对完整文本，防止替换时丢掉周围信息。
3. **分开回答两个问题。** 实现契约检查“程序有没有按本模式的设计执行”，公共标签评分检查“同一业务要求下谁做对了”。两套规则都符合各自设计，也可能得到不同的公共标签分数。
4. **逐条复核。** [统计模块](evaluation/metrics.py)计算混淆矩阵、准确率、精确率、召回率、F1 与脱敏文本完全匹配率。按样本 ID 打开[差异清单](experiments/phase-2.6/discrepancies.csv)，能追溯分数变化来自哪些请求。

</details>

## 技术组件

| 技术层 | 使用的组件 | 在本项目中的职责 |
| --- | --- | --- |
| 服务与数据 | Python 3.12、FastAPI、Uvicorn、Pydantic、HTTPX | 运行异步 HTTP 服务，校验 JSON，通过进程内客户端或真实网络验证接口。 |
| AI 安全与推理 | 原生规则、NVIDIA NeMo Guardrails、Mock、ModelShield、DeepSeek、SSE | 分别选择内容检查引擎与生成后端，审核完整回答后交付。 |
| 配置与状态 | YAML、JSON Lines、SQLite、Redis、etcd | 保存策略、审计事件和预算。可选 etcd 协调多网关发布状态。 |
| 开发与测试 | uv、Ruff、pytest、GNU Make、Bash | 锁定依赖、静态检查、运行用例，提供一致的工程命令。 |
| 镜像与交付 | Docker、Buildx、BuildKit、Compose、Git、GitHub Actions、SHA-256 | 构建镜像、复用缓存、验证多服务行为，关联源码、制品与校验摘要。 |
| 集群与路由 | Kubernetes、kind、Kustomize、Helm、Traefik、Metrics Server、HPA | 管理本地节点、分层配置、版本、内部路由与副本数。 |
| 运行观测 | Prometheus、PromQL、Grafana | 采集指标、查询运行趋势、展示负载变化和告警恢复。 |

[完整系统架构](docs/system-design.md) · [技术选型与取舍](docs/architecture.md) · [环境兼容矩阵](docs/platform-compatibility-matrix.md)

<details>
<summary><strong>展开完整系统架构图和请求生命周期图</strong></summary>

![系统架构，展示网关、评测、交付、集群和观测各部分如何连接](docs/media/architecture.png)

![请求时序，展示输入与输出拒绝、预算预留和模型调用的先后顺序](docs/media/lifecycle.png)

</details>

## 实验结果

### 四个网关如何共用一份账本

默认使用进程内限流和本地 SQLite 预算。启用 [Redis 模式](docs/distributed-quota.md)后，各副本按身份共用时间窗口、按供应商账户共用预算。计费请求需要 `Idempotency-Key`。Redis 不可用时网关拒绝请求，保留健康探针。

- [四副本演练](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/50728328158)在复制确认和暂停写入后终止原主库。控制器隔离旧实例、核对副本位点并切换路由。已发送但结果不明的请求留待核账。
- [跨主机演练](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/50728328244)在 AMD64 和 ARM64 两台机器上运行独立合成账户。第三台机器为每个账户恢复 72 条准入记录，再完成 24 笔请求。该实验验证异机冷恢复，未覆盖在线多主写入或网络分区仲裁。

### 六位数字是取件码还是普通编号

[离线分类器](evaluation/local_intent.py)用前一轮语境和当前文本判断六位数字的用途。在 [14 对中英文合成留出样本](experiments/intent/metrics.json)上，关键词规则漏报 3 次、误报 2 次，分类器漏报 0 次、误报 1 次。样本很小，未做外部盲测。该模型没有接入在线请求路径。[复算方法与限制](docs/local-intent.md)

### 1. 增加 NeMo 后，哪些决策变了？

在同一组 **60 条合成样本**上，按统一标签评分，Native 为 **50/60**，Hybrid 为 **60/60**。逐条对照发现，变化恰好来自预设的 10 条 NeMo 教学标记，输入和输出各 5 条。其余 50 条动作一致。这个实验验证了规则覆盖范围，不能据此推断真实业务的检出率。

[样本定义](datasets/security/v1/README.md) · [逐条对照](experiments/phase-2.6/comparison.csv) · [评测报告](docs/phase-2.6-report.md)

### 2. 多一层检查，请求要多等多久？

![历史 Mock 实验的客户端 P95 延迟对比，按并发 1、4、8 分组，单位为毫秒](docs/media/latency.png)

在这次 Linux ARM64 短测中，客户端并发为 4 时，Native 的 P95 为 **1.0938 ms**，Hybrid 为 **1.6837 ms**，相差约 **0.59 ms**。P95 表示约 95% 的请求在该时长内完成。两种模式、三个并发档合计 1,440 条计时样本，均使用 Mock。这个差值描述本次观测，无法预测真实模型的推理速度。

[实验方法与完整分位数](docs/phase-6-report.md) · [原始样本](experiments/phase-6/preview.json) · [统计代码](scripts/ops/obs_record.py)

### 3. 扩容和回退时，客户端还能收到回复吗？

在单节点 kind 实验中，健康请求推动 Native 副本数从 **1 → 2 → 3 → 2 → 1**。另一次可靠性采样覆盖升级、指定回退、未就绪候选、自动恢复和单 Pod 替换五个窗口。客户端发出 **303 次请求**，其中 45 次为聊天，未观察到失败。采样间隙仍可能发生中断，实验未覆盖多节点容灾。

[集群实测](docs/phase-5.7-report.md) · [快照与复算](experiments/phase-5.7/README.md) · [滚动更新手册](docs/kubernetes-reliability.md)

<details>
<summary><strong>更多验证记录与本机复验命令</strong></summary>

- [工程整改基线](docs/phase-8.1-report.md)记录了默认环境 1,437 项、增强环境 1,455 项测试通过。两套用例有重叠，数字对应[当次提交](experiments/phase-8.1/measurements.json)。
- [云端协议记录](docs/phase-7-report.md)包含两次实际 Flash 请求，分别验证 JSON 与审核后 SSE。常规回归使用模拟上游，两次调用不足以比较性能。
- 准备好 Python 3.12、uv 和项目依赖后，可以按需选择以下检查。完整容器与集群实验需要额外环境，详见[命令参考](REFERENCE.md)。

```bash
make setup-all           # 准备默认与 NeMo 环境
make ci-evaluation       # 校验数据集并复跑配对评测
make test-deepseek       # 使用模拟上游验证协议与预算
make test-observability  # 从历史样本复核性能指标
```

</details>

## 源码地图

| 从哪里开始 | 接下来读什么 |
| --- | --- |
| [`app/main.py`](app/main.py) → [`app/factory.py`](app/factory.py) | 从 Uvicorn 入口进入应用工厂，跟踪中间件、聊天路由和错误响应。 |
| [共享额度](app/access/shared.py) · [原子操作](app/access/transactions.py) · [账本审计](app/access/ledger.py) | 追踪一笔预留从派发到结算、超时与人工核账的过程。 |
| [推理适配器](app/modelshield.py) · [副本池](app/replica_pool.py) · [跨网关协调](app/distributed.py) | 对照 [ModelShield-CPP](https://github.com/Zykis1024/ModelShield-CPP) 理解请求授权，再看 [BinaryGuard](https://github.com/Zykis1024/BinaryGuard) 在发布前检查哪些程序。 |
| [`app/access/`](app/access/) · [`app/security/`](app/security/) · [`config/`](config/) | 对照[策略配置说明](docs/policy-configuration.md)，看身份、时间窗口和输入输出规则在哪里生效。 |
| [`app/observability/`](app/observability/) · [`deploy/observability/`](deploy/observability/) | 追踪一个指标从 Python 计数器到采集、告警和看板的路径。 |
| [`datasets/`](datasets/) · [`evaluation/`](evaluation/) · [`experiments/`](experiments/) | 从数据集定义追到评分程序，再核对实验版本、原始观测和报告。 |
| [`tests/`](tests/) · [`integration/`](integration/) | 对照默认回归、模拟上游与真实 NeMo SDK 集成测试。 |
| [`Makefile`](Makefile) · [`scripts/docker/`](scripts/docker/) · [`scripts/ops/`](scripts/ops/) | 从一条命令追到准备、构建、验收、回退和资源回收。 |
| [`deploy/`](deploy/) · [`.github/workflows/`](.github/workflows/) | 分别查看本机部署清单与 GitHub 托管工作流。 |

## 项目边界

| 已经验证 | 仍需另外建设或验证 |
| --- | --- |
| 文本对话 API、本地 Mock、模拟上游与 DeepSeek Flash 协议 | 面向终端用户的聊天产品、本地 GPU 推理、训练和模型优化 |
| 合成样本双向检查、Redis 跨副本限流和预算、独立账户异机冷恢复 | 真实数据效果、跨机在线复制与故障仲裁、持久化审计服务 |
| 容器集成、隔离交付演练、单节点扩缩容与故障恢复 | 对外镜像发布、自动部署到生产集群、多节点容灾和生产可用性承诺 |

源码版本为 `v0.1.0`。项目自有代码、文档、图示与合成样例采用 [Apache-2.0](LICENSE)，[第三方材料](THIRD_PARTY.md)按各自条款处理。仅在本机回环地址使用合成数据，请勿提交密钥、真实对话或未经审查的运行日志。

[贡献指南](CONTRIBUTING.md) · [质量门](docs/python-quality-gates.md) · [开发路线](docs/roadmap.md) · [项目讲解](docs/project-brief.md) · [AI 辅助开发记录](docs/ai-development-log.md) · [更新日志](CHANGELOG.md)

[使用边界](SECURITY.md) · [发行说明](RELEASE_NOTES.md) · [第三方依赖](THIRD_PARTY.md) · [隐私审查](docs/release/privacy.md) · [发布清单](docs/release/README.md)

[学习中心](docs/learning-center.md) · [社区准则](CODE_OF_CONDUCT.md) · [三仓学习路线](docs/three-projects.md)

**[v0.1.0 · 首个公开版归档](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/tag/v0.1.0)** · [ZIP](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/download/v0.1.0/SecureLLM-Infra-Lab-v0.1.0.zip) · [tar.gz](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/download/v0.1.0/SecureLLM-Infra-Lab-v0.1.0.tar.gz) · [SHA256SUMS](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/download/v0.1.0/SHA256SUMS)

---

<div align="center">

**01 安全网关**　 / 　[02 模型加载](https://github.com/Zykis1024/ModelShield-CPP/blob/main/README.zh-CN.md)　 / 　[03 制品审计](https://github.com/Zykis1024/BinaryGuard/blob/main/README.zh-CN.md)

</div>
