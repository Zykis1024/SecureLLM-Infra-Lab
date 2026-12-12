# Phase 3.7 · Docker 集成与最终验收

2026-12-13（上海时间）。开发分支 `infra/docker-final-acceptance` 从 `845c93c` 出发。工具提交 `97c30715346a28a52b65349f8405f404ebde2b15`，文件树 `90694a2c20014ac5ee95bfe890b94e5ddea57d7f`。测量从干净工作树开始。后续实验与文档提交不作为本组构建的来源。

## 目标和审查

让第一次检出代码的人能够独立启动网关，同时保留旧实验的确切镜像身份。复核了[构建定义](../Dockerfile)、[编排声明](../compose.yaml)与[任务表](../scripts/ops/tasks.py)。三目标与固定摘要可沿用。旧编排用原始引用，临时验收完成即删除构建标签。若直接把历史引用移到新镜像，旧报告会失去同一对象。保留版本化历史文件，新增检出专属清单以及仅覆盖 image 的临时配置。校验当前引用与文件来源后再交给原有服务管理器，退出选择范围后恢复历史选择。运行逻辑、业务契约和依赖锁保持不变。

[环境](../experiments/phase-3.7/environment.json)为 M5、macOS 27.2.1、24 GiB、Python 3.12.15、uv 0.13.1、Desktop 4.102.0、Engine 29.10.1、Compose 5.8.1、Buildx 0.39.0、BuildKit 0.35.1，容器为 Linux ARM64。改动前 verify 17/17，用时 309.817 秒。旧版独立克隆的 dev-check 可验证临时镜像，常驻网关仍需要原件。

## 新克隆与恢复

使用本地 Git clone --no-local --single-branch 另建目录。每次开始均无虚拟环境、项目缓存、.env 或 artifacts。引擎已有历史镜像，未实际清空引擎。通过当前选择路径、全套服务实际 ID 及离线测试核对没有使用历史镜像。

- `5208ae2` 的独立复建下载 Pillow 13.0.0 时超时，原锁原参数重试成功。第一份新版克隆中，三种网关均正常启动，综合验收却在直接对照目录创建处失败。
- `97c3071` 将控制组输出放在本次 Compose 运行内。新的独立克隆共 33 步，包括两次按预期拒绝。无当前清单时 CLI 为 3，运行手动项目时清理为 4。两次外层 Make 均返回 2。修复后 verify-current 16/16，295.296 秒，项目全部回收。
- 在无手动项目时查询端口返回 CLI 5，启动后查询正常。离线测试另覆盖丢失和损坏记录、输入变化、错误身份、中断回滚、并发与拒绝接管。未执行主机断电或人为破坏历史镜像。详见[失败记录](../experiments/phase-3.7/failure-handling.json)。

## 构建来源与组成

|目标|ID 前缀|逻辑字节|Python 包|Debian 包|CycloneDX 组件|
|---|---|---:|---:|---:|---:|
|Native|8a70aa2f8e86|230238370|15|105|122|
|Hybrid|6007e14f11a3|507778804|67|105|174|
|Evaluation|bae6c190788b|508148236|67|105|174|

以上为原目录工具提交样本。三者均用 Python 3.12.16。包与解释器均匹配各自的历史清单。[逐文件来源](../experiments/phase-3.7/source-inventory.json)、[引用与摘要](../experiments/phase-3.7/image-provenance.json)、[构建耗时](../experiments/phase-3.7/build-measurements.csv)可交叉核对。两轮独立复建都匹配依赖、受控文件和业务，层与 ID 均不同。缓存挂载仍可复用。详见[复建分析](docker-build-reproducibility.md)。

## 运行、业务和清理

|维度|结果|证据|
|---|---|---|
|运行约束|65532 用户与组、只读根、移除能力、禁止新增权限、64 MiB 临时区、1 CPU、1024 MiB、128 PID。每轮 Native 与 Hybrid 各 148 条核对，Evaluation 162 条|[运行观测](../experiments/phase-3.7/runtime-validation.json)|
|直接 HTTP|每轮 Native 22/22、Hybrid 24/24，均重复两次，覆盖成功、拒绝、限流与恢复|[结果](../experiments/phase-3.7/behavior-parity.json)|
|Compose|两个 gateway、integration-client、evaluation 与 evaluation-reader。每次全验收 10 项目，11 条 DNS 观测，184 项 HTTP 匹配。独立 Dual 集成为 92 项|[拓扑与身份](../experiments/phase-3.7/compose-validation.json)|
|生命周期|回环动态端口，启停、重启与重建后复核。手动状态独立，自动项目均回收|[时序](../experiments/phase-3.7/lifecycle-validation.json) · [清理](../experiments/phase-3.7/cleanup-validation.json)|
|评测|合成集 1.0.0。每轮 Native 正确 50/60、Mock 调用 55、SDK 事件 0。Hybrid 正确 60/60、调用 50、SDK 事件 100。两者各匹配历史 60/60|[双轮结果](../experiments/phase-3.7/evaluation-validation.json)|
|存储|离线写入、只读 Reader、跨 down 保留验证、复读再回收|[文件摘要](../experiments/phase-3.7/storage-validation.json)|

## 运维与测试

75 个 Make 目标全部解析并 dry-run，新增 13 项。默认 649、增强 667，分别增加 24。专项 NeMo 18、Docker 140、Compose 93、Operations 67，与大套件重叠。自动化命令在相同检出使用锁，已运行的手动服务会阻止释放镜像。重复构建核验后返回 REUSED。两轮 verify-final 各 17/17，外层 385.368 与 386.371 秒。独立 verify-historical 含预检 18/18，310.418 秒。高成本流程在工具提交做两次总验收，独立历史入口与新检出验收各一轮，合并后主线另测。小样本不用于估计生产延迟分位数。

[矩阵](docker-acceptance-matrix.md) · [命令计时](../experiments/phase-3.7/performance-summary.json) · [验收步骤](../experiments/phase-3.7/regression-summary.json) · [异常恢复](docker-recovery.md)

## 集成状态与交接

`390559e` 分离 Compose 引用，`c694798` 增加运维入口，`5208ae2` 增加离线验证，`97c3071` 修复克隆问题。实验归档记录的是合并前结果。PR、主线 Actions、最终 Git 身份和 Docker 状态在远程合并后核验，单列在交付回执。已有 CI 只验证 Python 基础范围，不能替代本机 Docker 证据。

本机可进入[下一阶段设计](ci-cd-readiness.md)。未验证空引擎、AMD64、生产推理、跨主机容错和真实吞吐。见[阶段总结](phase-3-final-report.md)。

[PR #15](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/15) · 实验归档提交 567b21b，首版文档 9b8c732。该版本的 [CI 检查](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49024159694) 已通过。最后一次文档更新与合并后结果以对应提交的 Actions 为准。
