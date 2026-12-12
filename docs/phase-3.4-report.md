# Phase 3.4 · 容器运行安全与加固验收

2026-12-12 至 13 日，上海时间。开发分支 `infra/container-runtime-hardening` 从 `fba6eff` 开始。工具 `2f53b76`，证据 `f4210d3`。在本机 ARM64 条件下，三个目标的双配置运行、行为对照及组件清单验证均通过。下一步可开始规划服务编排。

## 验证对象

初始 Desktop 停止，按需启动。M5 24 GiB，macOS 27.2.1，宿主 Python 3.12.15，Docker Desktop 4.102.0、Engine 29.10.1、desktop-linux、cgroup v2。对当前输入和 Git 原始文件逐项计算摘要，与[构建记录](../experiments/phase-3.3/build-manifest.json)匹配。以下为复用的 linux/arm64、Debian 12、Python 3.12.16 镜像，没有重建或发布。

|本地引用|Image ID|
|---|---|
|securellm-gateway:native-dba0d2236f6a|sha256:0baee63697057339a168851ee58ad17868f08ed197a5162af6d3d724deaeb23e|
|securellm-gateway:hybrid-dba0d2236f6a|sha256:aaf386c937fe5c68b525d6eddbb7aea27fa27374106eadc26ac83843066d5720|
|securellm-evaluation:dba0d2236f6a|sha256:8dfee8ead0db7a465b6325f5f97d9acd7e7624648fdb9051a537666c704f171f|

完整镜像源 `dba0d2236f6aa15b5dc97460257f46eb4056517b`。运行 YAML 的 SHA-256 为 `114af031333f828aeade396f0b8ba32f6b7ec20d50b4c61e48db0227ee9f689b`。[九次运行来源](../experiments/phase-3.4/image-provenance.json)分别记录镜像、工具和配置。

## 约束与核验

基线沿用镜像用户、默认能力、可写容器层及 10 秒停止期限。两组均非特权、无新增能力、无额外 init，预算为 1 CPU、1 GiB。加固组显式指定 65532:65532、丢弃全部能力、禁止获得新权限、只读根、64 MiB 的 /tmp tmpfs、128 个任务上限及 15 秒停机期限。三个目标均观察到预期用户、有效能力为零、加固组 NoNewPrivs 为 1 和根挂载只读。两个网关每组观测 4 次，批处理每组 6 个作业核验配置，其中独立 Hybrid 作业另查进程。合计 28 次观测，916 项字段匹配，无 OOM 终止。详见[核验明细](../experiments/phase-3.4/runtime-validation.json)。

两个服务均为 bridge 加随机宿主回环端口，检查 /health、Docker healthy、身份、限流、响应和审计。临时合成配置仅运行时传入。每服务每组五种错误配置按预期退出，正常退出码为 0。停止释放端口，重启后内存额度恢复。批任务无端口且断网，基线从容器层复制，加固用 0700 临时目录绑定 /results，导出后只读挂载两轮结果进行复核。无项目根目录挂载。见[存储说明](docker-readonly-filesystem.md)。

## 实测结论

- Native 两轮各 22 项，Hybrid 两轮各 24 项。各组匹配宿主且基线匹配加固。Hybrid 通过实际 NeMo Guardrails 0.25.0 初始化、输入和输出规则及审计断言。模型仍为 Mock。
- v1 数据集 SHA-256 为 `6f27470e6c9041f37e1dfa34194e14d0e3f6fc28537e01678dc7b719085d13a3`。每组两轮各复用 60 条，两个模式契约均 60/60。Native 与 Hybrid 分别匹配业务标签 50、60 条，调用 Mock 55、50 次，NeMo 阶段事件 0、100 次。240 对模式与轮次结果一致，逐行对照 Phase 2.6，摘要对照 Phase 3.3。两组各有六个作业成功退出并完成所需导出。
- HTTP 就绪中位数以 ms 计，Native 689.130 → 694.084，Hybrid 1215.868 → 1213.116。请求期 CPU 为 1.12% → 1.30% 和 1.57% → 1.39%，内存为 37.21 → 37.38 和 66.15 → 66.96 MiB。[实测表](docker-runtime-benchmarks.md)列出创建、启动、停机及采样口径。三次启动和单点资源读数仅描述本机，批处理未得有效资源快照。
- [组件清单](docker-component-inventory.md)分别包含 15、67、67 个 Python 包和各 105 个 Debian 包。另计应用和解释器，三份 CycloneDX 1.6 已按官方 JSON Schema 验证。未覆盖完整文件级依赖和许可。

## 回归、操作与交付

运行 [runtime.sh](../scripts/docker/runtime.sh) 的 validate、inspect all、test all、compare all、inventory all。操作要求见[工具说明](../scripts/docker/README.md)。预检探针与正式记录分开，正式实验来自干净提交的 compare 和 inventory。

|测试集|变更前|变更后|
|---|---:|---:|
|默认|389|465|
|增强|407|483|
|NeMo 专项|18|18|
|Docker 离线|64|140|
|基础设施|14|14|

测试集存在重叠。uv 锁、一致性、两套依赖、Ruff、Bash 语法、历史双轮复现、三镜像检查与旧脚本均通过。Ubuntu CI 负责默认环境，ARM64、增强 SDK 和容器实测来自本机。[PR #11](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/11) 的[首次 CI](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49005242551)已通过，对应文档提交 1008956。最终版本和合并后检查可从 [PR 检查](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/11/checks)和 [main 工作流](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/workflows/ci.yml?query=branch%3Amain)追溯。

## 实际问题与边界

1. Engine 返回中可选 Init 键缺失，直接字段模板失败。对可选项使用 index，缺省按无额外 init 规范化，保留必需项断言。
2. 独立评测导出还包含两份运行级文件。根据真实报告结构区分单模式和双模式文件集，保留逐案、指标和文件集合检查。
3. 短时作业可能在采样前结束。保留空值，启动、完成、导出和退出状态分别记录。

正式运行逐次核验资源清理。合并前实机复核结束时，容器、卷、自定义网络和运行中的构建均为零。镜像 563.2 MB，构建缓存 6.081 GB。Desktop 在复核期间运行，最终按初始状态和并发任务检查结果恢复。保留本机正式镜像、历史标签、缓存和本地脱敏结果。未验证 AMD64、跨主机挂载、生产密钥托管、真实模型或高并发。下一阶段可迁移目标配置到 Compose，另测服务发现、跨容器 HTTP 和持久化。本轮没有实施编排。
