# 系统架构与请求生命周期

[中文](../README.md) · [English](../README.en.md) · [架构决策](architecture.md) · [运行参考](../REFERENCE.md)

## 系统架构 · System architecture

[打开架构大图](media/architecture.png) · [打开请求时序大图](media/lifecycle.png)

实线表示调用、产物或依赖，虚线表示配置、观测或需要显式启用的路径。图中的本机工具与托管 CI 属于不同执行环境。应用的云端适配器只在显式启用时处理指定模型的请求。

```mermaid
flowchart TB
    subgraph Runtime["Gateway / 请求处理"]
        CLI["Client or ASGI evaluator"] --> API["FastAPI + ChatContext"]
        API --> AD["Identity · sliding window · schema"]
        AD --> IN["Input policy"]
        IN --> MODEL{"Model selection"}
        MODEL --> MOCK["Default Mock"]
        MODEL -.-> CLOUD["Opt-in provider"]
        CLOUD <--> DB[("SQLite budget ledger")]
        CLOUD <-->|HTTPS| DS["DeepSeek API · external"]
        MOCK --> OUT["Output policy"]
        CLOUD --> OUT
        OUT --> REPLY["JSON / reviewed SSE"]
        CFG["YAML + optional NeMo"] -.-> IN
        CFG -.-> OUT
    end
    subgraph Obs["Metrics / 观测"]
        AUD["Audit metadata"]
        MET["Optional metrics"]
        MET --> PROM["Prometheus + rules"] --> GRAF["Grafana"]
    end
    API -.-> AUD
    API -.-> MET
    subgraph Delivery["CI / 构建验收"]
        GIT["Git + uv.lock"] --> PY["Python CI + paired evaluation"]
        PY --> BUILDX["Buildx · Native / Hybrid / Evaluation"]
        BUILDX --> CT["Container contracts"]
        CT --> ROLLBACK["Loopback delivery and rollback"]
        CT --> ART["Evidence + hashes"]
        ROLLBACK --> ART
        ART --> VERIFY["Independent download and verification"]
    end
    subgraph Local["Local / 本机实验"]
        BUILD["Local builds from same checkout"] --> COMPOSE["Compose · gateway + offline evaluation"]
        BUILD --> KIND["kind · Helm · Service · HPA"]
        FIX["Synthetic provider fixture"] --> COMPOSE
        FIX --> KIND
    end
    GIT --> BUILD
    COMPOSE -.-> API
    KIND -.-> API
    classDef key fill:#dcf6ef,stroke:#137d72,color:#143a38
    classDef external fill:#fff0dd,stroke:#ac6a20,color:#693910
    classDef local fill:#edf3ff,stroke:#7896ca,color:#193968
    classDef op fill:#f5f1ff,stroke:#9583c2,color:#433365
    classDef checks fill:#f0f8f6,stroke:#599184,color:#164339
    class GIT,PY,BUILDX,CT,ROLLBACK,ART,BUILD,COMPOSE,KIND,FIX local
    class AUD,MET,PROM,GRAF op
    class CLI,AD,IN,MODEL,OUT,CFG,MOCK,CLOUD,DB checks
    class API,VERIFY,REPLY key
    class DS external
```

- **网关**　入口由 [应用工厂](../app/factory.py)组装。检查模式决定是否增加本地 NeMo 规则。模型后端决定是否请求外部服务。这两项配置彼此独立。
- **评测与交付**　[标注集](../datasets/security/v1/README.md)经 [evaluation](../evaluation/) 进入 ASGI 应用，配对比较两种检查模式。镜像仅在受控环境加载，交付演练使用回环仓库。图中没有从 GitHub 到开发集群的自动部署。
- **运行平台**　[Compose](../compose.yaml)、[Helm](../deploy/helm/securellm/) 和[监控栈](../deploy/observability/)按实验分别启动。仅显式开启时提供指标。审计事件与指标分别记录，Grafana 不读取原始聊天正文。

## 请求生命周期 · Request lifecycle

`POST /v1/chat/completions` 的路径如下。代码入口依次为 [ChatContext](../app/observability/request_context.py)、[路由](../app/factory.py)、[Pipeline](../app/security/pipeline.py) 和 [Provider](../app/deepseek.py)。图中所有终止分支均直接返回。

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant G as Gateway
    participant P as Policy
    participant M as Mock or provider
    participant L as Budget ledger
    participant A as Audit and metrics
    C->>G: POST messages
    G->>G: Request ID, authenticate, rate limit
    G-->>A: Admission decision
    break Admission rejected
        G-->>C: 401 / 429 / 503
    end
    G->>G: Validate JSON, model and stream option
    break Invalid payload
        G-->>C: 400 / 422
    end
    G->>P: Check all messages, apply masks
    opt Hybrid mode
        P->>P: NeMo checks processed last user message
    end
    P-->>A: Input decision
    break Input denied or check unavailable
        G-->>C: 403 / 503 without generation
    end
    alt Mock
        G->>M: Processed messages
        M-->>G: Deterministic text
    else Enabled cloud model selected
        G->>M: Processed messages and stream preference
        M->>L: Reserve local budget
        M->>M: Fetch and buffer provider response
        M->>L: Account for observed usage
        M-->>G: Complete text and usage
    end
    break Backend, budget or timeout error
        G-->>C: Mapped error, no generated content
    end
    G->>P: Native output check and optional NeMo
    P-->>A: Output decision
    break Output rejected or check unavailable
        G-->>C: 403 / 503, no retry on policy decision
    end
    G-->>C: JSON or reviewed cloud SSE
    G-->>A: Completion metadata and duration
```

图中云端分支展开成功路径，账本预留失败会在调用外部模型前结束。上游已产生的用量不会因输出被拦截而自动撤销。结果不明时可能保留额度。错误请求同样经过中间件的完成记录路径。详见[预算和故障边界](deepseek.md)与[审计说明](audit-logging.md)。

## 如何读图复验

1. 运行[三请求演示](demo/README.md)，核对第三行的模型调用次数。
2. 运行 `make setup-all` 后执行 `make test-nemo`，核对 Hybrid 确实调用 SDK。
3. 用 `make test-deepseek` 检查模拟云端协议与预算。仅在[平台准备](kubernetes-platform.md)完成后运行 `make deepseek-verify`。这两个验证入口都不需要真实上游密钥。
4. 通过[实验目录](../experiments/README.md)核对交付、伸缩与监控各自的测量条件。
