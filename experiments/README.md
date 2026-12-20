# 实验索引 · Engineering evidence

[项目首页](../README.md) · [文档导航](../docs/README.md) · [发布清单](../docs/release/README.md)

每条结论都应能回答三个问题。输入来自哪个版本？在什么平台执行？哪些条件没有覆盖？下表将可复算原始材料与历史摘要分开。目录编号与[工程路线](../docs/roadmap.md)对应。

|主题|存档|能够验证的内容与限制|
|---|---|---|
|输入、输出策略与 NeMo|[标注集](../datasets/security/v1/README.md) · [2.6 配对记录](phase-2.6/README.md) · [指标](../docs/evaluation-metrics.md)|60 条合成样本的逐例差异。只代表规则契约和教学标记|
|镜像和 Compose|[3.7 归档](phase-3.7/README.md) · [历史复建](phase-3.7/build-reproducibility.json) · [历史 SBOM](phase-3.7/sbom/)|旧提交的三目标构建及行为，不代表当前软件物料清单。层和 ID 的新约束见 [8.1](../docs/phase-8.1-report.md)|
|自动化交付|[4.7 归档](phase-4.7/README.md) · [联合记录](phase-4.7/joint.json) · [验收方法](../docs/ci-cd-acceptance.md)|关联运行、树、镜像和制品。回环交付不代表对外发布|
|Kubernetes|[5.3 恢复](phase-5.3/README.md) · [5.7 平台](phase-5.7/README.md)|单节点 kind 与 CPU 伸缩。健康负载不代表模型业务流量|
|性能|[Phase 6 样本](phase-6/preview.json) · [复算定义](../docs/phase-6-report.md)|工作区预验收，1,440 条计时样本另加 16 次预热和 13 次策略请求|
|共享配额|[实测数据](distributed-quota/acceptance.json) · [复验方法](../docs/distributed-quota.md)|同机 1、2、4 副本的滑动窗口、幂等记账和 Redis 停机恢复，仅使用模拟上游|
|模型协议|[模拟上游](phase-7/preview.json) · [历史 Flash](phase-7/flash.json) · [方法](../docs/phase-7-report.md)|模拟协议回归和两次真实小样本分开报告，不评估通用回答质量|
|工程整改|[8.1 测量](phase-8.1/measurements.json) · [方法](../docs/phase-8.1-report.md)|按 pytest 进程统计语句与分支，宿主之外的实际运行单独验收|
|整理前基线|[精选摘要](phase-9/baseline.json) · [原 CI](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49693527561)|主线 `d872645` 与独立构建提交 `50ccbed` 共用源码树。原始收据在本机，摘要不能独立证明原始运行|
|开源准备|[Phase 11 离线验收](phase-11/readiness.json) · [审查范围](../docs/release/privacy.md)|私库候选的干净克隆，双环境回归与历史证据复核。公开、正式发行和真实外部贡献未执行|

## 复核顺序

1. 记录 `git rev-parse HEAD HEAD^{tree}` 和当前平台。按[环境指南](../CONTRIBUTING.md)建立两套 Python 环境。
2. 运行 `make ci-full` 验证 Python、SDK 和配对评测，再用 `make ci-history` 核对既有 CI 证据。用 `.venv/bin/python -B -m scripts.ops.obs_record experiments/phase-6/preview.json` 复算历史性能。
3. 在兼容主机上按[操作说明](../REFERENCE.md)构建当前镜像。对干净提交分别运行 `make kube-platform-verify`、`make obs-verify` 和 `make deepseek-verify`，核对提交、树、清理状态与模拟调用数。
4. 新结果留在忽略目录 `artifacts/`，审查后另建版本化摘要。保留失败和重试的区别，避免用最新结果覆盖历史测量。GitHub Actions 归档有保留周期，失效时按源码重跑并记录新的运行号。
