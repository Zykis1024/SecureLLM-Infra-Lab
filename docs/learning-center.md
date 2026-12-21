# 学习中心 · Learning center

[中文首页](../README.md) · [English](../README.en.md) · [三仓学习路线 · Three projects](three-projects.md) · [本机演示](demo/README.md) · [报告索引](../experiments/README.md)

从一条合成请求出发。先预测响应，再运行演示，最后对照源码。默认使用 Mock，不需要付费模型。阅读与离线问答无需 Docker，容器和集群演练另需运行环境。

| 主题 / Topic | 要回答的问题 | 练习与验证依据 |
| --- | --- | --- |
| 网关 / Gateway | 邮箱脱敏后模型收到了什么？ | [基础](learning.md) · [演示](demo/README.md) |
| 内容安全 / Guardrails | 为什么两种模式的评分会相差十条？ | [评测](learning-phase-2.6.md) · [差异](../experiments/phase-2.6/discrepancies.csv) |
| 容器 / Containers | 镜像 ID 不同，怎样比较运行内容？ | [容器复盘](learning-phase-3.7.md) · [隔离重建](docker-build-reproducibility.md) |
| 交付 / CI and delivery | 旧提交的测试通过，为什么还需要复验？ | [流水线](learning-phase-4.7.md) · [交付审批](release-approval.md) |
| 集群 / Kubernetes | 如何观察旧副本被替换和回退？ | [集群](learning-phase-5.7.md) · [可靠性](kubernetes-reliability.md) |
| 监控 / Observability | 客户端 P95 与看板值为何不同？ | [指标](learning-phase-6.md) · [原始实验](phase-6-report.md) |
| 模型成本 / Provider | 请求被拒绝后是否可能产生费用？ | [云端协议](learning-phase-7.md) · [预算](deepseek.md) |

## 复盘 / Review

从[项目讲解](project-brief.md)挑一个设计问题，给出结论、依据、适用范围，并说明什么实验可以改变结论。历史问答保留当时的环境和版本。当前命令以 [REFERENCE](../REFERENCE.md) 为准。

Start with the [English quick start](../README.en.md). Predict each decision, then compare the response and Mock call count. The linked study notes are in Chinese. Recorded latency measures the local Mock path. No cloud account is needed to follow the walkthrough.
