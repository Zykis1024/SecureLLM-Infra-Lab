# 文档导航 · Documentation

[工程手册](tour.zh-CN.md) · [Engineering guide](tour.md)

[中文首页](../README.md) · [English](../README.en.md) · [API 与命令参考](../REFERENCE.md) · [按阶段查找](roadmap.md) · [实验与证据](../experiments/README.md)

[学习中心](learning-center.md) · [贡献流程](../CONTRIBUTING.md) · [社区准则](../CODE_OF_CONDUCT.md) · [许可证](../LICENSE)

## 从问题出发

|要解决的问题|先读|再动手|
|---|---|---|
|如何不使用密钥跑一次？|[演示脚本与截图](demo/README.md)|运行 `.venv/bin/python -B -m docs.demo.report`|
|请求在何处被终止？|[架构与时序](system-design.md) · [设计决策](architecture.md)|[认证](authentication.md) · [限流](rate-limiting.md) · [审计](audit-logging.md)|
|Native 和 Hybrid 差别是什么？|[策略配置](policy-configuration.md) · [NeMo](nemo-guardrails.md)|[评测方法](security-evaluation.md) · [指标](evaluation-metrics.md)|
|怎样从干净检出构建？|[环境矩阵](platform-compatibility-matrix.md) · [项目运行参考](../REFERENCE.md)|[镜像复现](docker-build-reproducibility.md) · [运维手册](operations-runbook.md)|
|如何判断一次构建可信？|[Python 质量门](python-quality-gates.md) · [镜像验收](docker-image-verification.md)|[容器集成](docker-container-integration-ci.md) · [缓存](ci-cache-strategy.md) · [制品复核](ci-artifacts-and-evidence.md)|
|交付失败如何恢复？|[版本管理](version-management.md) · [发布审批](release-approval.md)|[回退手册](rollback-runbook.md) · [联合验收](ci-cd-acceptance.md)|
|如何搭建本机集群？|[依赖准备](kubernetes-local.md) · [工作负载](kubernetes-workloads.md)|[滚动恢复](kubernetes-reliability.md) · [伸缩与 Helm](kubernetes-platform.md)|
|性能数据代表什么？|[监控手册](observability.md) · [样本口径](phase-6-report.md)|[原始样本](../experiments/phase-6/preview.json)|
|云端调用会产生费用吗？|[DeepSeek 接入](deepseek.md) · [运行边界](../SECURITY.md)|[协议验收](phase-7-report.md) · [模拟上游](../scripts/ops/deepseek_fixture.py)|
|如何下载和核验源码？|[源码发行清单](release/README.md) · [第三方材料](../THIRD_PARTY.md)|[隐私审查](release/privacy.md) · [发行说明](../RELEASE_NOTES.md)|

## 三条建议阅读路线

- **准备演示**　[两页报告](demo/README.md) → [系统图](system-design.md) → [证据索引](../experiments/README.md) → [项目讲解](project-brief.md)。
- **参与维护**　[贡献指南](../CONTRIBUTING.md) → [Git 流程](git-workflow.md) → [工程整改](phase-8.1-report.md) → [排障](troubleshooting.md) → [CI 排障](ci-troubleshooting.md)。
- **系统学习**　[网关基础](learning.md) → [配对评测](learning-phase-2.6.md) → [容器](learning-phase-3.7.md) → [CI/CD](learning-phase-4.7.md) → [Kubernetes](learning-phase-5.7.md) → [监控](learning-phase-6.md) → [云端协议](learning-phase-7.md)。

历史 `phase-*-report.md`、学习题和面试记录保留测量时的版本与限制。当前默认行为以应用代码、[双语首页](../README.md)及新检出验证为准。文档中以 `artifacts/` 开头的路径是运行后生成的本地记录。
