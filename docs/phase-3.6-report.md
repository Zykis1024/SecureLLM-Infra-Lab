# Phase 3.6 · Docker 自动化运维验收

2026-12-13，infra/docker-operations-automation，基线 1f829ed。核心运维代码 8062fec，首批测量 53bbe56，空环境修复与追加测试 4450bd9，[实验归档](../experiments/phase-3.6/) e7b65e1。完整测试概要以修复后版本为准。所有运行仅使用本机合成流量。

## 验收结论与平台

Apple M5、10 核、24 GiB、macOS 27.2.1 arm64，Make 3.81、Bash 3.2.57、Python 3.12.15、uv 0.13.1、Ruff 0.17.7、pytest 9.2.0。Docker Desktop 4.102.0 最初停止，实测时启用 desktop-linux，CLI/Engine 29.10.1、Compose 5.8.1、Buildx 0.39.0、BuildKit 0.35.1。引擎为 Linux ARM64。详见[环境快照](../experiments/phase-3.6/environment.json)。

## 工程实现

[Makefile](../Makefile) 默认 help，62 个公开目标全部经过 dry run 和实际分组执行。format 在临时副本运行。Bash 负责引导，Python 管理依赖、受控子进程、状态和报告。沿用原有脚本与 Compose 配置，不改业务、依赖、镜像输入、运行策略及历史数据。参阅[命令清单](../experiments/phase-3.6/command-inventory.json)、[架构](operations-architecture.md)、[开发体验](developer-experience.md)及[决策记录](architecture.md)。

空环境引导原先选到系统 Python 3.9，加载 datetime.UTC 失败。改为 uv 离线选择已安装的 3.12，带空格目录内从零重跑两次 setup-all 通过，再验证格式化与只读格式检查。帮助换行转义和 macOS 内存探测也已修正。doctor-python 与 doctor-docker 可独立定位依赖或引擎问题。check 包含锁、依赖、Ruff、编译、Bash 及 Make 配方检查。

## 镜像和手动项目

build 返回 REUSED，三个正式目标均来自 dba0d2236f6a，另保留早期 Native 镜像和别名。dev-check 在 53bbe56 上构建和测试了独立的 Native、Hybrid、Evaluation 临时镜像，用时 88.588 s，未覆盖正式标签。新的工作区可试建当前源码。原始身份仍是历史 Compose 的前提。

|首轮实测|ID 前缀|宿主回环端口|CPU 快照|内存字节|
|---|---|---:|---:|---:|
|Native|a21a42f44352|51743|11.23%|44082135|
|Hybrid|2357aae0eb83|51835|11.28%|74480353|
|Dual Native|92df3fa571cd|51915|0.32%|43872420|
|Dual Hybrid|3d6a6208518c|51916|0.31%|73735864|

以上地址已释放。status 与 ports 读取实时对象，健康通过要求 Docker 和 HTTP 同时成功。双服务 restart 保留两个 ID，端口变为 51960、51961。recreate 得到 fbffaaa183c5、5ac7b92b9dff 及 51981、51982。网关在各自容器内使用 8000。logs 过滤到有限事件计数。stats 补充 PIDs、网络与块 I/O。[服务记录](../experiments/phase-3.6/service-validation.json)与[资源快照](../experiments/phase-3.6/resource-observations.csv)可交叉核对。

## 并发、异常与清理

同模式重复启动保持容器身份，切换模式被拒绝。两次并发 up-dual 分别返回 Make 2 与 0，等待超时的一方未创建额外项目。保留这组手动服务运行两轮独立集成测试，92 项对照匹配，手动 ID 不变。并发 down 两者均成功，一方释放资源，另一方确认已停止。记录同目录替换，互斥锁随描述符关闭释放。详见[并发设计](idempotency-and-concurrency.md)。

实机额外验证了无服务健康检查和越界日志参数。CLI 4、5、2 均由 Make 映射为 2。测试模拟错误响应、子进程超时、异常退出、状态文件损坏及清理失败。子进程组限时终止，无法确认归属时拒绝清理，保留状态供复核。参阅[诊断](logging-and-diagnostics.md)和[故障手册](troubleshooting.md)。

clean-dry-run 后清理匹配的 80 份字节码，再次清理为零。无全局清理。两轮验收结束后容器、项目、自定义网络与卷均为零，正式镜像和历史别名保留，临时标签已移除。镜像占 563.2 MB，构建缓存由 6.081 GB 增至 6.906 GB，保留共享缓存。详见[资源边界](resource-cleanup.md)。

## 自动化测试与行为复核

|范围|基线|最终工具|
|---|---:|---:|
|默认|558|625|
|增强|576|643|
|NeMo SDK|18|18|
|Docker 离线|140|140|
|Compose 离线|93|93|
|运维新增|0|67|
|基础设施冒烟|14|14|

前两项包含运维和历史离线用例。增强环境还含 NeMo 专项，不相加。首次测量 619 / 637，追加六项引导、健康和管道回归后再跑。完整 verify 初次 311.414 s，修复后两次 303.277 s 和 302.557 s。每次 17 项通过，零失败、跳过和不可用。最后一轮的 [步骤与耗时](../experiments/phase-3.6/workflow-measurements.csv)包含独立预检、数据集校验、双轮复现、运行策略、容器加固和 Compose。具体对照见[性能实验](operations-benchmarks.md)。

最后一轮 Compose 的 10 个项目均回收。DNS 核对 11 项，内部真实 HTTP 184/184 契约匹配，包含预期拒绝。断网任务在命名卷中导出，再由只读任务验证跨 down 持久性。v1 合成数据 60 条，Native 正确 50 条，Hybrid 正确 60 条，真实 NeMo 0.25.0 事件分别为 0 和 100。两模式与各自历史基线均匹配 60 条，首轮与复轮一致。见[结果与导出散列](../experiments/phase-3.6/behavior-parity.json)。不能据此推断真实攻击拦截率。

## 集成与限制

[本地操作手册](operations-runbook.md)保留旧入口，新增 [Make 基础](makefile-fundamentals.md)、[服务操作](service-operations.md)和[100 问](learning-phase-3.6.md)。GitHub 基础 CI 在 Ubuntu 上运行既有检查，不包含 Desktop 全量验收。以实际 PR 的提交、检查和合并记录为准。

仅覆盖单机、单实例内存额度和 Mock，未实测 Linux AMD64 容器，也未配置生产凭据托管、分布式调度、监控或高可用。下一阶段 3.7 重点是新环境复现与 Docker 交付总验收。

[PR #14](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/14) 将本阶段工作提交至 main。[首轮 CI](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49016291718) 已通过，检查对象为文档提交 03d4d53。后续文档提交对应的最新检查及合并状态以 PR 时间线为准。代码审查覆盖 Make 变量传递、进程回收、状态归属、报告脱敏和历史兼容性，未以本地通过代替 GitHub 检查。
