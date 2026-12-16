# SecureLLM-Infra-Lab

**中文** · [English](README.en.md)　|　[文档导航](docs/README.md) · [架构与时序](docs/system-design.md) · [演示](docs/demo/README.md) · [实验索引](experiments/README.md)

一个可以在单机上复验的 **LLM 网关与云原生工程实验室**。从一条聊天请求出发，追踪网关如何校验身份、处理输入、调用模型、审核输出，再通过镜像构建、集群演练和运行指标检查交付结果。

**Python 3.12 · FastAPI · NeMo Guardrails · Docker · Kubernetes · Prometheus · Grafana**

当前软件版本 `0.1.0`，尚未发布。仓库保持私有，开源许可待定。见[发行说明草案](RELEASE_NOTES.md)和[使用边界](SECURITY.md)。

## 先运行三条请求

准备 Python 3.12 和 [uv](https://docs.astral.sh/uv/)，在仓库根目录执行。首次安装需访问依赖源或使用完整缓存。演示本身无需 Docker、GPU、模型权重或 API 密钥。

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -B -m docs.demo.report
```

打开本机生成的 `artifacts/demo/gateway.html`。演示在进程内向真实 FastAPI 路由发出合成请求，核对审计决策、响应和 Mock 调用次数。第二条消息中的示例邮箱被替换，第三条在调用模型前就被拒绝。

![三条合成请求的实际演示结果，放行和脱敏均返回 200，拒绝返回 403 且模型调用为零](docs/media/gateway.png)

要验证真实回环端口，可在 macOS 上运行 `.venv/bin/python -m tests.live_access`。长期运行服务需要配置访问身份，空的 `.env.example` 无法直接启动。[API 与环境变量](REFERENCE.md) · [演示讲解与截图复现](docs/demo/README.md)

## 从一条请求到一次交付

```mermaid
flowchart LR
    A[客户端] --> B["FastAPI<br/>认证与限流"]
    B --> C["输入检查<br/>Native / Hybrid"]
    C --> D{后端}
    D --> E[默认 Mock]
    D --> F[可选 DeepSeek]
    E --> G["输出检查<br/>Native / Hybrid"]
    F --> G
    G --> H["JSON<br/>审核后 SSE"]
```

- **检查引擎**　Native 使用配置化规则，Hybrid 叠加 NeMo 本地检查。两种模式都能使用 Mock。拒绝和检查故障会终止后续处理。
- **模型后端**　默认 Mock 会回显已处理文本。显式启用并选择 [DeepSeek](docs/deepseek.md) 后，审核过的上下文会发送至第三方并可能按量计费。云端 SSE 在整段输出审核后重新分帧。
- **交付与运行**　GitHub Actions 验证 Python、三种镜像和容器集成，独立下载并复核构建证据。Kubernetes、监控和模拟上游全链路另在兼容的本机运行。

[完整架构与请求生命周期](docs/system-design.md) · [设计决策](docs/architecture.md) · [交付与回滚](docs/automated-delivery.md)

## 证据与边界

|问题|已记录的结果|复核入口|
|---|---|---|
|两种规则引擎差在哪里？|60 条合成样本，公共标签分类 Native 50/60，Hybrid 60/60。差异来自专用教学标记。|[样本与配对实验](experiments/phase-2.6/README.md)|
|代码和镜像如何验收？|Phase 8.1 默认 1,437 项、增强 1,455 项通过。套件重叠。同平台同输入复建核对层和镜像 ID。|[测量记录](experiments/phase-8.1/measurements.json) · [验收方法](docs/phase-8.1-report.md)|
|集群故障后能否恢复？|单节点 kind 验证滚动更新、回退和 CPU 自动伸缩，负载来自健康请求。|[集群记录](experiments/phase-5.7/README.md)|
|检查链路的延迟是多少？|两种模式、三个并发档、1,440 条 Mock 计时样本。|[方法与数据](docs/phase-6-report.md)|
|云端协议是否跑通过？|历史两次 Flash 小样本验证 JSON 与审核后 SSE，常规回归使用模拟服务。|[协议与用量记录](docs/phase-7-report.md)|

合成规则命中率不能外推到真实内容风险，Mock 吞吐量不能用于估算模型容量。仅使用合成数据和本机回环地址。单进程限流、本地账本和尽力写入的审计都有适用范围。

## 选择下一步

|目标|入口|
|---|---|
|读代码|[应用工厂](app/factory.py) · [访问控制](app/access/) · [检查管线](app/security/pipeline.py) · [可观测性](app/observability/)|
|运行测试|[贡献指南](CONTRIBUTING.md) · [Python 质量门](docs/python-quality-gates.md) · [CI 证据](docs/ci-artifacts-and-evidence.md)|
|部署到本机|[Docker 操作](REFERENCE.md) · [Kubernetes](docs/kubernetes-platform.md) · [监控与压测](docs/observability.md)|
|理解项目|[路线图](docs/roadmap.md) · [项目讲解与面试](docs/project-brief.md) · [AI 辅助开发记录](docs/ai-development-log.md)|
|审查发布范围|[第三方材料](THIRD_PARTY.md) · [隐私](docs/release/privacy.md) · [发布前清单](docs/release/README.md) · [更新日志](CHANGELOG.md)|
