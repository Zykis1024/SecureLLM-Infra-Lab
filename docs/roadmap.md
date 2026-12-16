# 开发路线与主线状态

|阶段|范围与验收|PR 与状态|原始头 → main 合并提交|
|---|---|---|---|
|0|[原生环境](verification.md)|原生已验证，容器见 3.1|—|
|1|[FastAPI 与 Mock](verification.md)|已进入 main|67816bb|
|2.1|[输入检查](phase-2.1-report.md)|[#1](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/1) 已合入 main|c2836a4 → 5ee073c|
|2.2|[输出检查](phase-2.2-report.md)|[#2](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/2) 已合入 main|4fc2eaf → 97d56e6|
|2.3|[策略与审计](phase-2.3-report.md)|[#3](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/3) 已合入 main|e506187 → 3b014c7|
|2.4|[身份与限流](phase-2.4-report.md)|[#4](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/4) 已合入 main|afdb94e → 30aec6d|
|2.5|[NeMo Guardrails](phase-2.5-report.md)|[#5](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/5) 已合入 main|24b7964 → 7ba2d71|
|2.6|[安全效果评测](phase-2.6-report.md)|[#6](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/6) 已合入 main|b395a33 → c637d18|
|2.7|[主线集成与验收](phase-2.7-report.md)|[#7](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/7) 已合入 main|51c6b0e → 56e8b39|
|3.1|[Docker 环境](phase-3.1-report.md)|[PR #8](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/8) · 两轮实机验证通过|验证版本 364b12c|
|3.2|[Native 镜像](phase-3.2-report.md)|[PR #9](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/9) · ARM64 双轮对照通过|构建源 1f7af83 · 实验归档 4211108 · 合并 3bac8be|
|3.3|[三个目标与缓存](phase-3.3-report.md)|[PR #10](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/10) · [ARM64 三目标通过](../experiments/phase-3.3/)|正式镜像 dba0d22 · 缓存与独立复建 3684496|
|3.4|[容器运行安全](phase-3.4-report.md)|[PR #11](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/11) · 三目标双配置验证通过|工具 2f53b76 · 归档 f4210d3 · 合并 c70f727|
|3.5|[Docker Compose](phase-3.5-report.md)|[PR #12](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/12) · ARM64 多服务与离线持久化通过|工具 6e757f6 · 归档 d4ec116|
|3.6|[运维自动化](phase-3.6-report.md)|[PR #14](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/14) · [验收数据](../experiments/phase-3.6/) · ARM64 本地通过|工具 53bbe56 · 引导修复 4450bd9|
|3.7|[容器综合验收](phase-3.7-report.md)|当前检出、历史复现与双轮综合验收通过|[PR #15](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/15) · 工具 97c3071|
|4.1|[跨平台 CI 验收](phase-4.1-report.md)|Mac 与 Ubuntu Python 实测、ARM 容器采样|[PR #16](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/16) · 工具 550609d|
|4.2|[Python 质量门](phase-4.2-report.md)|[PR #17](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/17) · 实测结论见 Checks|819e2cc · 归档 ecd4c8b|
|4.3|[Docker 镜像 CI](phase-4.3-report.md)|[PR #18](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/18) · 最终状态见 Checks|工具 d1878f6|
|4.4|[容器集成 CI](phase-4.4-report.md)|[PR #19](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/19) · 最终状态见 Checks|工具 3c008d4|
|4.5|[缓存和制品](phase-4.5-report.md)|[PR #20](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/20) · 最终状态见 Checks|见工具头与对照记录|
|4.6|[隔离交付和回退](phase-4.6-report.md)|[PR #21](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/21) · 主线结果见 Checks|工具 729ed27|
|4.7|[综合验收](phase-4.7-report.md)|[PR #22](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/22) · 最终状态见 Checks|工具 8a11fab → 129ec40|
|5.1|[本地集群兼容性](phase-5.1-report.md)|[PR #23](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/23) 三轮独立 kind 实验|5508abf → da7d926|
|5.2|[工作负载部署与分层配置](phase-5.2-report.md)|[PR #24](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/24) 双网关与配置恢复|5efe444 → 0c57e7a|
|5.3|[更新、回滚与可靠性](phase-5.3-report.md)|[PR #25](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/25) 双副本与回退|8bb0132 → 1fc6910|
|5.4|[资源管理与伸缩](kubernetes-platform.md)|配额、资源指标和真实 CPU HPA|实测 41b009a|
|5.5|[网络与服务治理](kubernetes-platform.md)|内部 Ingress、模式路由、直连限制|实测 41b009a|
|5.6|[Helm 封装](../deploy/helm/securellm/)|安装、升级、回滚、卸载|实测 41b009a|
|5.7|[Kubernetes 综合验收](phase-5.7-report.md)|单集群连续验收与回收|实测 41b009a|
|6|[可观测性与性能工程](observability.md)|[双模式实测与复算](phase-6-report.md)|工作区实测与提交后独立验收|
|7|[DeepSeek 云端推理](deepseek.md)|[双协议实测与平台复核](phase-7-report.md)|Flash 小样本、离线集成与独立回归|
|8|全项目独立验收|[复核结论](phase-8.1-report.md)及待办|54e7a3d|
|8.1|[工程整改与复验](phase-8.1-report.md)|文档、测试清单、运维恢复、工具下载与镜像身份|[PR #29](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/29) → d872645|
|9|[项目整理与开源准备](release/README.md)|双语入口、架构、演示、材料清点与发布草案|已完成|
|11|[原库公开与源码发行](release/README.md)|Apache-2.0、双语发行说明、源码包与校验清单|[v0.1.0](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/tag/v0.1.0)|

[工程整理 PR #7](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/7) 从 `chore/phase-2-integration` 提交到 main，最终状态和合并提交见该链接。详见[合并关系与 CI](git-integration-plan.md)、[开发流程](git-workflow.md)。


## Phase 11 · 原库公开准备

已选择 Apache-2.0，准备源码首版、社区规范和工程复核。公开、标签、发行与镜像分开决策。详见[清单](release/README.md)。

## 后续阶段（均为计划）

|阶段|工作|验收方向|
|---|---|---|
|后续|公开决策与系统学习|完成授权和发布前复核，按架构、实验、故障演练顺序学习|

[容器准备清单](docker-roadmap.md) · [架构与实验规划](architecture.md)。实验 B 与 C 尚未开展。
