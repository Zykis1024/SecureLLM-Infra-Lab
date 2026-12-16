# SecureLLM-Infra-Lab v0.1.0 · Draft / 发行说明草案

**未发布 · Unreleased**　拟议首个源码版本。没有正式发行日期、发布标签、下载附件或外部镜像地址。自有材料采用 [Apache-2.0](LICENSE)。首版计划仅发布源码，仓库公开、标签和发行仍待分别确认。详见[发布清单](docs/release/README.md)。

**Source only.** The proposed source distribution includes project code, tests, documentation, synthetic fixtures and deployment definitions. It excludes runtime images, dependencies, real data, credentials and raw CI archives. [License](LICENSE) · [Third-party scope](THIRD_PARTY.md) · [Verification](docs/release/README.md)

## What is included / 主要能力

|组件|范围|
|---|---|
|Gateway|FastAPI 聊天接口、身份校验、单进程滑动窗口、结构化审计、确定性 Mock|
|Policy|Native 输入输出策略与可选 NeMo Hybrid 模式、版本化合成评测集|
|Delivery|三目标 Docker 构建、Compose、GitHub Actions、独立证据复核、回环交付与回退演练|
|Platform|本机 kind、Helm、配置变更、滚动恢复、CPU HPA、Prometheus 与 Grafana|
|Provider|显式启用的 DeepSeek 适配器、预算预留、审核后 SSE 和离线模拟服务|
|Documentation|[中文](README.md)和[英文](README.en.md)首页、[系统图](docs/system-design.md)、[演示](docs/demo/README.md)与[证据索引](experiments/README.md)|

## Installation and verification / 安装与验证

Use Python 3.12 and uv from the repository root. The initial sync requires package access or a complete cache. The demo uses an in-process Mock and archived metrics. No paid call is needed.

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -B -m docs.demo.report
.venv/bin/python -m pytest -q -W error tests
```

在兼容的 Apple Silicon 主机上按[平台指南](docs/kubernetes-platform.md)准备 Docker Desktop 和集群工具。托管 CI 另验 Linux AMD64。不同平台的测试结果与镜像 ID 分开解释。

## Compatibility and limits / 兼容性与限制

- The project defaults to Mock. An enabled cloud backend sends reviewed context off device and can incur fees. Cloud SSE is buffered until output review completes.
- 服务仅供本机合成实验。聊天端点要求 Bearer 身份。早期无认证示例需要迁移到[当前访问配置](docs/authentication.md)。只兼容所列文本聊天子集。
- 检查使用有限规则和合成标记。单机 SQLite、进程内限流、单节点实验、短期负载与尽力写入的审计均不提供生产可用性保证。
- [验收基线](experiments/phase-9/baseline.json)来自整理前主线。最终发行时需记录获批提交与复验结果，核实许可和材料清单。详细变更见 [CHANGELOG](CHANGELOG.md)。

## Recovery / 回退

首次发行尚无正式旧版本。若候选不符合预期，停止交付并保留证据。演练环境按[回退手册](docs/rollback-runbook.md)恢复已验证的上一组对象。云端模型不参与回退实验。发行前问题按[安全反馈说明](SECURITY.md)处理。
