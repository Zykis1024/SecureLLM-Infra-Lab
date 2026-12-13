# Phase 4.1 工程验收 · 2026-12-13

本报告固定于 [PR #16](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/16) 的工具快照。目标是确认同一套 Python 检查能从 Apple Silicon 移到 Linux，并保持既有 Desktop 验收。基础提交 `ddae1e06d67f9e4f9c78c8440f6cf47390ba8e19`。分支 `infra/ci-platform-baseline` 上，`a6499b4` 增加平台与入口，`550609d` 加入远端检查。随后独立提交实验和说明。最终头、主线合并及其运行结果以 [提交记录](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/16/commits) 与对应 Checks 为准。

## 从原始基线到工具提交

[原始测量](../experiments/phase-4.1/baseline.json)复跑默认 649、增强 667、专项 18、Docker 离线 140、Compose 离线 93、运维 67。当前镜像 16 项与历史 18 项通过。原 CI 最近十个成功样本仅说明已观察的默认检查，详见[基线](ci-engineering-baseline.md)。旧流程的覆盖缺口包括增强环境、完整脚本目录和实际运行平台证据。

|环境|验证方法|结果|
|---|---|---|
|Mac M5，macOS 27.2.1，10 CPU，24 GiB|本机，Bash 3.2.57，Make 3.81，Python 3.12.15|默认 686，增强 704，NeMo 18，平台 37，离线 Docker 140、Compose 93、运维 67|
|Ubuntu 24.04 AMD64|托管作业，Bash 5.2.21，Make 4.3，Python 3.12.16|默认 686，增强 704，NeMo 18，平台 37，运维 67|
|Debian 12 ARM64|Desktop 下独立评测容器|Python 3.12.16、平台观测和成对评测；未跑整套 pytest|

增强包含默认及专项，平台与离线子集不可累加。原 CI [49047720011](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49047720011) 作业 28 秒，新增 [49047720133](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49047720133) 作业 70 秒，实际检出 `dd0c4e891d1011d07403ba0ea0dc05fcf1f84d56`。两者成功。详见[执行机](github-runner-environment.md)及[时长分组](../experiments/phase-4.1/performance-summary.json)，计时含初始化，下载与队列未单独计量。

## 检查与限制

- [平台识别](cross-platform-engineering.md)将系统、CPU、CI 声明和运行能力分开。保留 Bash 引导，复用 Python CLI，18 个 Shell 文件通过语法检查。对 [81 个目标](makefile-platform-support.md)逐项核对帮助、注册、预演和适用的参数解析。
- [Python 验收](python-ci-compatibility.md)用 uv 0.13.1 同步两套环境，检查锁、依赖、原生 Wheel、导入、数据集和历史复现。实际 NeMo 0.25.0 在 Ubuntu 与 ARM 容器各跑两组 60 条样本。Native 和 Hybrid 分别记录 0 和 100 个事件。未新增项目依赖。
- [新克隆](../experiments/phase-4.1/fresh-clone-validation.json)位于含空格和中文的目录，开始时没有项目环境和本地报告。15 步成功，结束后核对归属并回收。宿主工具、引擎与部分缓存可能复用。
- [Docker 回归](../experiments/phase-4.1/regression-summary.json)覆盖 Current、Historical 和独立复建。切换提交后旧 Current 不匹配，按原有流程重新构建使能力恢复。历史输入不变。引擎和多架构的静态结论见 [Docker 分层](docker-linux-compatibility.md)。
- [异常用例](../experiments/phase-4.1/failure-handling.json)覆盖缺项、未知平台、提示冲突、子进程超时及证据写入异常。连接器不可用时切换同身份 CLI，计费接口未能提供用量。没有把模拟异常记作 Linux 事故。
- 仅保存必要检查和聚合统计。工作流权限只读，未上传原始日志或运行目录。历史归档与原 CI 按 Git 差异保护。临时容器与测试克隆已清理，最终主线镜像和 Desktop 状态在合并后单独复核。

## 结论

[兼容性矩阵](platform-compatibility-matrix.md)覆盖 29 项能力和六类环境。工具快照满足 Python 跨平台验收，可进入 [4.2 设计](python-ci-readiness.md)。尚无原生 Linux ARM64 主机、Windows、Linux 应用镜像构建及生产交付验收。
