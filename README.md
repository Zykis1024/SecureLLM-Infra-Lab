![SecureLLM-Infra-Lab · 大模型安全网关与云原生工程实验室](docs/media/securellm.svg)

**中文** · [English](README.en.md) · [快速开始](#快速开始) · [架构](docs/system-design.md) · [实验](experiments/README.md) · [文档](docs/README.md)

**SecureLLM-Infra-Lab 是连接应用与大语言模型的安全网关。** 它通过一个聊天接口验证调用方身份、限制请求频率、处理敏感信息，并审核模型生成的回答。

假设你在开发一个客服助手。用户把邮箱写进对话，模型会看到原文吗？如果模型自己生成了一个邮箱，又由谁来处理？你可以在本机逐条验证，再用 Docker 和 Kubernetes 观察同一服务如何升级、扩容和恢复。

## 模型到底看到了什么？

下面三条消息都发往 `POST /v1/chat/completions`。演示使用 **Mock 回显模型**，它会把收到的最后一条用户消息原样带回，让你直接看见输入检查改变了什么。

![本机演示结果。普通消息放行，邮箱替换为 [EMAIL]，教学标记触发 403 且模型调用为零](docs/media/gateway.png)

- **放行**　`hello` 得到 `Mock: hello`。请求经过输入和输出检查，模型调用一次。
- **脱敏**　`demo@example.com` 也返回 `200`，但模型收到的已经是 `[EMAIL]`。只看状态码会漏掉这个区别。
- **拦截**　教学标记 `[DEMO_BLOCK]` 触发输入规则。客户端收到 `403`，模型调用次数为 **0**。

[查看演示代码](docs/demo/report.py) · [跟着五分钟演示复现](docs/demo/README.md) · [查看逐步请求时序](docs/system-design.md)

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

## 一条请求经过哪些检查？

| 环节 | 网关做什么 | 实现入口 |
| --- | --- | --- |
| ① 识别调用方 | 为请求分配 ID，验证 Bearer 凭据，按调用方执行滑动窗口限流。认证失败返回 `401`，超额返回 `429`。 | [请求上下文](app/observability/request_context.py) · [限流器](app/access/rate_limiter.py) |
| ② 检查对话 | 校验消息格式，对本次提交的整段对话执行输入策略，连同历史消息一起检查。只有处理后的内容才会进入生成步骤。 | [请求结构](app/schemas.py) · [输入规则](app/security/input_guard.py) |
| ③ 调用模型 | 默认使用本地 Mock。启用并选中 DeepSeek 时，网关先预留预算，再调用云端，并依据返回的用量记账。 | [适配器](app/adapters.py) · [云端调用](app/deepseek.py) · [预算账本](app/budget.py) |
| ④ 审核回答 | 检查模型新生成的内容，必要时替换或拒绝。检查服务异常时返回 `503`，不会交出未经审核的回答。 | [双向检查](app/security/pipeline.py) · [输出规则](app/security/output_guard.py) |
| ⑤ 追踪结果 | 用请求 ID 关联策略版本、阶段、动作和耗时。审计记录省略聊天正文与凭据，汇总指标可供 Prometheus 采集。 | [审计事件](docs/audit-logging.md) · [指标实现](app/observability/metrics.py) |

### 同样是 403，模型费用可能不同

输入被拒绝时，网关返回 `input_policy_blocked`，生成尚未开始。若用户输入合规，但模型在回复里生成了受限内容，网关可能返回 `output_policy_blocked`。此时云端已经完成生成，**仍可能产生费用**。

这也解释了为什么云端流式响应需要等待。网关先收齐回答，检查跨片段的内容，再通过 SSE 分帧发送。客户端要多等一段时间，换来的是在首段文字发出前审核完整回答的机会。[查看路由实现](app/factory.py) · [查看跨片段拦截实验](docs/phase-7-report.md)

### 检查规则和模型后端可以分别选择

| 选择 | 默认路径 | 可选路径 |
| --- | --- | --- |
| **谁检查内容** | **Native** 按[配置规则](config/security.yaml)执行放行、脱敏和拒绝。 | **Hybrid** 在原生处理后增加 NVIDIA NeMo Guardrails 本地检查，检查处理后的最后一条用户消息和最终回复，可追加拒绝。 |
| **谁生成回复** | **Mock** 在本机回显处理过的消息，适合调试与回归。 | **DeepSeek** 通过外部 API 生成回答，支持 JSON 和审核后 SSE。 |

可以先固定 Mock，只切换 Native 与 Hybrid，单独观察增加一层检查带来的变化。两种模式都不要求下载大模型。[NeMo 集成](docs/nemo-guardrails.md) · [策略配置](docs/policy-configuration.md)

> **数据与费用**　显式启用并选择 [DeepSeek](docs/deepseek.md) 后，处理过的对话上下文会离开本机，可能按量计费。请仅使用允许外发的合成数据。规则脱敏可能遗漏内容。

## 从本机运行到容器交付

同一套网关还可以用来回答三个工程问题。打包后行为有没有变？升级失败能不能恢复？增加检查后请求慢了多少？

| 要验证的能力 | 实验内容 | 操作手册 |
| --- | --- | --- |
| **Docker 与 Compose** | 多阶段构建 `native`、`hybrid`、`evaluation` 三个目标。并排启动双网关，比较容器和本机的业务响应，独立运行评测。 | [从干净检出构建](docs/docker-fresh-clone.md) · [容器权限](docs/docker-runtime-security.md) |
| **GitHub Actions** | 检查锁文件、Ruff 和两套 Python 测试。三种镜像各构建两轮，执行容器集成测试，再由独立任务下载并核对制品来源、摘要和业务结果。 | [CI 工作流](.github/workflows/ci.yml) · [证据校验](docs/ci-artifacts-and-evidence.md) |
| **发布与回退** | 在隔离的本机回环镜像仓库中演练版本审批、交付和回退。外部镜像发布仍关闭。 | [交付流程](docs/automated-delivery.md) · [回退手册](docs/rollback-runbook.md) |
| **Kubernetes 与 Helm** | 在本机单节点 kind 集群部署双网关，验证 Service 路由、配置切换、探针、滚动更新、故障恢复和 CPU 自动伸缩。 | [部署配置](docs/kubernetes-workloads.md) · [集群演练](docs/kubernetes-platform.md) |
| **Prometheus 与 Grafana** | 采集延迟、请求数、错误与策略动作，用客户端样本核对看板，并观察告警触发和恢复。 | [看板与采样](docs/observability.md) |

托管 CI 验证代码、镜像、容器和交付证据。集群、监控和模拟上游的完整演练在兼容的本机单独运行。[完整架构图与请求时序](docs/system-design.md) · [设计取舍](docs/architecture.md)

## 用实验回答三个问题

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

## 继续探索

- **读代码**　[应用工厂](app/factory.py) · [检查管线](app/security/pipeline.py) · [评测工具](evaluation/) · [部署清单](deploy/)
- **参与开发**　[贡献指南](CONTRIBUTING.md) · [质量门](docs/python-quality-gates.md) · [实验索引](experiments/README.md) · [更新日志](CHANGELOG.md)
- **了解项目**　[开发路线](docs/roadmap.md) · [项目讲解](docs/project-brief.md) · [AI 辅助开发记录](docs/ai-development-log.md)

**使用范围**　当前版本 `0.1.0`，私有仓库，尚未发布，开源许可待定。仅在本机回环地址使用合成数据。限流状态按进程维护，预算账本保存在本机，审计采用尽力写入。多副本全局配额、持久审计和生产可用性仍需另外设计与验证。

[使用边界](SECURITY.md) · [发行说明草案](RELEASE_NOTES.md) · [第三方依赖](THIRD_PARTY.md) · [隐私审查](docs/release/privacy.md) · [发布清单](docs/release/README.md)
