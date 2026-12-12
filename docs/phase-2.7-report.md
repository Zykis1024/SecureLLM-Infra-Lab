# Phase 2.7 · 主分支集成与验收

2026-12-12 · macOS 27.2.1 arm64 · Python 3.12.15 · uv 0.13.1 · Ruff 0.17.7 · pytest 9.2.0。网关使用 FastAPI 0.165.2、Pydantic 2.14.4、HTTPX 0.29.0、Uvicorn 0.56.0，增强环境安装 nemoguardrails 0.25.0。

## 版本边界

本地 main 初始为 67816bb。远程 main 已增加经用户确认的 CI 提交 24583cb。六个分支按输入、输出、策略审计、访问控制、NeMo 和评测连续依赖，最高分支为 b395a33。工作区干净。仅操作 Zykis1024/SecureLLM-Infra-Lab 私有仓库，用户授权在合并期间临时关闭自动删除头分支。

|PR|头提交|合入 main|状态|
|---|---|---|---|
|[#1](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/1)|c2836a4|5ee073c|已合并，主线 CI 通过|
|[#2](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/2)|4fc2eaf|97d56e6|已合并，主线 CI 通过|
|[#3](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/3)|e506187|3b014c7|已合并，主线 CI 通过|
|[#4](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/4)|afdb94e|30aec6d|已合并，主线 CI 通过|
|[#5](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/5)|24b7964|7ba2d71|已合并，主线 CI 通过|
|[#6](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/6)|b395a33|c637d18|已合并，主线 CI 通过|

[逐项审查记录](git-integration-plan.md)与[完整提交清单](../experiments/phase-2.7/integration-manifest.json)列出原目标、变更范围、父提交及 CI。六个分支保留，自动删除选项在该批合并后恢复。主线累计新增 112 个文件、修改 9 个、删除 0 个，+15613 / −133 行。相对第六个分支只多出已确认的 CI，工作流内容未变。保留 87639e7、2f10bf7、5a7c7a0 等实验历史。

## 工程检查与回归

复核应用工厂、认证与额度顺序、异常响应、检查引擎、审计、配置边界、可选依赖和测试隔离。历史变更新增直接依赖 PyYAML 和可选 NeMo。整理阶段没有修改业务代码、依赖或部署配置。对版本化文件、历史内容及忽略规则进行隐私筛查，未发现需移除的真实凭据、个人绝对路径、虚拟环境或本地运行日志。筛查结果仅限本次检查范围。

|实测项|集成前 b395a33|集成后 c637d18|
|---|---|---|
|默认 pytest|325 通过，2.89 秒|325 通过，2.78 秒|
|增强 pytest|343 通过，3.63 秒|343 通过，3.55 秒|
|NeMo 专项|18 通过，1.03 秒|18 通过，0.99 秒|
|Ruff 规则与格式、锁文件、两个环境 pip check|通过|通过|
|真实 HTTP 聊天请求数，依次为审计、访问、NeMo、评测|35 / 38 / 33 / 24 通过|35 / 38 / 33 / 24 通过|
|数据校验与历史双轮复核|通过|通过|

三个 pytest 集合重叠，均无失败或跳过。回环请求不含健康检查。[回归记录](../experiments/phase-2.7/regression-summary.json) · [运行方法](../README.md)

## 实验 A 复现

在干净的 `c637d18149628aecc56d24ef4f3ee4762eede880` 运行两轮，每轮两种模式各 60 次，共 240 次有效执行。默认环境另有 60 次原生对照。数据 v1.0.0 的 SHA-256 为 `6f27470e6c9041f37e1dfa34194e14d0e3f6fc28537e01678dc7b719085d13a3`。

|模式|正确率|宏精确率|宏召回率|宏 F1|误报率|漏报率|精确脱敏|模式契约|
|---|---|---|---|---|---|---|---|---|
|native|50/60|88.89%|83.33%|82.22%|0%|25%|20/20|60/60|
|hybrid|60/60|100%|100%|100%|0%|0%|20/20|60/60|

两轮复核通过。[历史主轮](../experiments/phase-2.6/)执行版本为 `2f10bf71f14c4cecebd87948329ec854f2ab16e6`。比较实验条件时仅代码提交不同，运行 ID 与时刻独立保留。[19 份稳定文件](../experiments/phase-2.7/evaluation-comparison.json)与历史归档逐字节一致。原生模式少识别 5 条输入和 5 条输出专用教学标记。合成样本上的结果不支持推断真实语义识别能力。

## 工程整理与剩余工作

[工程整理 PR #7](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/7) 从 `chore/phase-2-integration` 提交到 main，基于 c637d18。最终合并 SHA 以 [main 历史](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commits/main/)及交付记录为准，避免报告自引用。

更新[首页](../README.md)、[架构](architecture.md)、[路线图](roadmap.md)、[学习索引](learning.md)和[开发记录](ai-development-log.md)。新增[变更记录](../CHANGELOG.md)、[贡献指南](../CONTRIBUTING.md)、[安全说明](../SECURITY.md)、[工作流](git-workflow.md)、[总结](phase-2-summary.md)、[学习问答](learning-phase-2.7.md)与[复验证据](../experiments/phase-2.7/)。

主线可作为[环境准备](docker-roadmap.md)起点。尚未进行 Docker、完整 CI/CD、Kubernetes、监控、性能测试或真实推理。现有单进程 Mock、确定性规则与尽力审计限于本地教学。
