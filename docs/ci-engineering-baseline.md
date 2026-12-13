# 持续集成基线

以 `ddae1e0` 的 [.github/workflows/ci.yml](../.github/workflows/ci.yml) 为对照。基线不依赖本地 Desktop。项目的 Python、Compose 与镜像验收分别有不同前置条件。当前阶段将平台兼容性独立验证，原 CI 仍提供快速反馈。

|检查|已有 CI|本阶段额外验证|
|---|---|---|
|触发与资源|PR、main push、手动，Ubuntu 24.04，10 min|目标 main 的 PR、main push、手动，15 min，同 ref 取消过时任务|
|权限与源码|contents read，checkout 不持久化凭据|相同策略，核验实际 HEAD 和事件 SHA|
|Python 与 uv|3.12，pip 二进制安装 uv 0.13.1，locked 且 no-build|两个隔离环境，检查锁与依赖完整性|
|质量|app、tests 的 Ruff 检查与格式、编译|扩展至 evaluation、integration、scripts，含 Bash 语法|
|测试|默认 pytest，警告视为错误|平台、运维、默认和增强、真实 NeMo 专项|
|评测|默认单测提供部分覆盖|验证数据集、比较历史报告、重新计算两种模式的事件数|
|Docker 构建、冒烟、Compose|无|仅探测环境，实机验证留在本机|
|SBOM、制品上传、Registry、部署|无|后续阶段单独建设|

[历史样本](../experiments/phase-4.1/github-actions-history.json)为改动前最近 10 次，均成功，计数随提交变化。只有 PR 和 push 实际样本才用于相应结论，缺失触发类型不推断。服务端开始至更新时间与 Job 耗时分别列出，更新时间可能包含收尾。账户用量查询不可得，未增加预算，也未启用付费运行器。

## 官方资料与应用范围

查阅日期 2026-12-13。以下文档用来判断工具语义，实际版本和可用性以本项目执行记录为准。

- [标准托管运行器与架构](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
- [工作流触发、权限、Shell 和超时](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)
- [PR 合并测试与手动触发](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows)
- [Action 完整 SHA 与权限](https://docs.github.com/en/actions/reference/security/secure-use)
- [私有仓库计费](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
- [Ubuntu 24.04 预装工具](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md)
- [多平台构建与模拟](https://docs.docker.com/build/building/multi-platform/)
- [Desktop 网络与 Linux VM](https://docs.docker.com/desktop/features/networking/)
- [Compose 服务、网络和卷](https://docs.docker.com/compose/intro/compose-application-model/)
- [uv 跨平台解析](https://docs.astral.sh/uv/concepts/resolution/)
- [Ruff 检查](https://docs.astral.sh/ruff/linter/)
- [pytest 执行](https://docs.pytest.org/en/stable/how-to/usage.html)
- [Python 系统识别](https://docs.python.org/3/library/platform.html)
- [Wheel 平台标签](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/)
- [NeMo 安装](https://docs.nvidia.com/nemo/guardrails/latest/get-started/installation-guide)
- [GNU Make 虚拟目标](https://www.gnu.org/software/make/manual/html_node/Phony-Targets.html)
- [Bash 管道退出状态](https://www.gnu.org/software/bash/manual/html_node/Pipelines.html)
- [Checkout 版本](https://github.com/actions/checkout/releases)
- [Setup Python 版本](https://github.com/actions/setup-python/releases)
