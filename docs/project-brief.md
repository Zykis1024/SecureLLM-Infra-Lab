# 项目讲解、简历与面试素材

[演示流程](demo/README.md) · [实验索引](../experiments/README.md) · [开发记录](ai-development-log.md)

## 简历候选文案

**SecureLLM-Infra-Lab ｜个人工程实验项目 ｜Python、FastAPI、Docker、GitHub Actions、Kubernetes、Prometheus**

- 在 AI 辅助开发流程中搭建 LLM 网关，串联身份校验、限流、双向规则、审计及可选 DeepSeek 后端。以进程内模拟和容器集成分别验证输入拒绝、输出检查与预算处理。
- 建立 Native / Hybrid 配对评测，按 60 条预标注合成样本逐例分析差异。定位 10 条专用教学标记带来的分类变化，区分规则契约与真实语义能力。
- 将三目标镜像构建、容器集成和回退演练接入 GitHub Actions，独立复核 CI 与交付制品。排查镜像时间戳及索引差异，在同平台两个隔离构建器中验证各目标层和镜像 ID 一致。
- 用 kind 和 Helm 演练滚动回退与 CPU 弹性伸缩。一次单节点健康负载实验记录 18,997 次请求、0 次错误，峰值 3 个就绪副本。用 Prometheus、Grafana 和客户端原始样本复核延迟与告警恢复。

按实际参与程度选用两到三条，保留个人项目、AI 辅助和实验条件。尚未亲自复现或不能解释的部分应先练习，不写成独立完成、团队管理或线上生产业绩。

**English résumé option**

Built an AI-assisted LLM gateway lab with FastAPI and optional NeMo checks. Compared two policy pipelines on 60 synthetic cases and verified three Docker targets across isolated same-platform builders. Rehearsed rollback and CPU scaling on a single-node kind cluster, with separate evidence for Mock traffic and provider protocol checks.

## 60 秒项目介绍

> 我想验证一条模型请求从进入网关到部署交付的完整路径。演示里，我先发送普通消息、示例邮箱和拒绝标记，再用审计结果和 Mock 调用次数解释处理顺序。模型接入默认关闭外部调用，DeepSeek 走独立预算和协议检查。交付环节我会重点讲一次复建失败。两次应用文件相同，镜像 ID 却不同。对照实验把层时间和构建证明分开验证，最后在相同平台的隔离构建器上逐目标复核。项目验证了本机工程流程，生产容量和真实模型质量还要另外测。

## 按岗位选择技术亮点

|岗位方向|讲解顺序|可展示证据|
|---|---|---|
|AI Infra / 平台工程|多阶段构建 → 镜像身份 → 容器与集群恢复|[镜像复验](phase-8.1-report.md) · [Kubernetes](phase-5.7-report.md)|
|Python 后端|ASGI 准入 → 配置与状态 → 外部调用失败和结算|[中间件](../app/observability/request_context.py) · [账本](../app/budget.py) · [后端](../app/deepseek.py)|
|AI 安全工程|规则边界 → 双向审核 → 合成评测与误差分析|[检查管线](../app/security/pipeline.py) · [评测](phase-2.6-report.md)|
|DevOps / SRE|同次运行证据 → 交付回退 → 伸缩和告警恢复|[联合验收](ci-cd-acceptance.md) · [基线摘要](../experiments/phase-9/baseline.json)|

## 面试追问与答题要点

1. **怎样证明被拒绝的输入没有调用模型？** 仅凭 403 无法区分输入和输出拒绝。对照输入阶段审计、适配器调用计数和响应错误码。输出拒绝可能已经产生上游费用。
2. **为什么 Hybrid 多答对 10 条？** 标签集中安排了 NeMo 专属的教学标记。对照两种模式的样本 ID 与拒绝阶段才能解释差异。不能声称真实攻击检测率提升。
3. **为什么 SSE 仍可能等很久？** 上游片段先缓冲，完成整段检查后再分帧。上游首段、审核完成、客户端首正文是三个时间点。应在同一批请求上分别测量。
4. **镜像 ID 不同能直接推断代码不同吗？** 不能。先核对提交与输入，再对依赖、运行文件、层 DiffID、配置和索引逐层对照。单平台本地导出使用单独的 CI 证据，外部发行需另备来源证明。
5. **如何判断回退真的有效？** 在演练中先验证目标集和运行版本，注入预期的版本不匹配，检查事件顺序、选择器落盘状态和恢复后探针。一次命令退出为零不能替代业务核验。
6. **18,997 次请求能说明什么？** 只说明该次健康接口负载下的伸缩及错误情况。业务容量另需请求长度分布、真实上游配额、并发、成本和持续时间。
7. **为什么应用覆盖率高，全仓仍较低？** 统计包括大量运维代码，外部进程与容器运行不自动计入 pytest 主进程。用隔离测试补偿和恢复分支，同时保留独立端到端收据。
8. **多实例部署还缺什么？** 当前限流按进程、预算账本按本机维护。多实例需要统一额度、结算幂等、故障核账与可恢复存储，还要验证跨节点行为。
9. **哪些地方有真实付费验证？** 历史 Flash 两次合成问答只验证 JSON 和审核后 SSE。常规 CI、演示和集群实验都用模拟上游。不能据此给出模型质量或长期可用性结论。
10. **如何说明 AI 辅助的范围？** 展示一次从验收失败到补测与修复的提交，分别说明自己的需求选择、审阅与复核，以及工具参与的实现和测试。以可复现实验支撑回答。

更多题库见[容器](interview-docker-engineering.md)、[CI](interview-ci-acceptance.md)、[集群](interview-kubernetes-platform.md)、[可观测性](interview-observability.md)和[模型接口](interview-deepseek.md)。
