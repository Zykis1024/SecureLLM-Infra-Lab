# Phase 3.3 · 多阶段镜像与双模式交付验收

2026-12-12，开发分支 `infra/multi-stage-images`。从 [3.2 主线](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/3bac8be59432f0acee06bcc7f649211363355771)出发。范围为本机 Linux ARM64、合成数据和 Mock。未发布远程镜像。

## 交付来源与边界

- [正式源码 dba0d22](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/dba0d2236f6aa15b5dc97460257f46eb4056517b) 来自干净工作树。M5、24 GiB、macOS 27.2.1，宿主 Python 3.12.15，Desktop 4.102.0，Engine 29.10.1，BuildKit 0.35.1，uv 0.13.1，容器 Python 3.12.16。
- [Dockerfile](../Dockerfile)以固定摘要共享 Bookworm Python 底座。独立 builder 执行锁定安装和依赖检查，仅向相同路径复制虚拟环境。服务目标各 26 个文件、201424 字节。批任务 37 个、274258 字节，含生成的来源记录。按提交提取并再次过滤，不带 .git 和宿主环境。
- [实验脚本修正 3684496](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/3684496012bc9487252da83eeed50697c7453cfa)仅改变缓存实验。正式镜像、归档与合并提交分别追踪，使用[逐文件清单](../experiments/phase-3.3/build-manifest.json)复核三组输入。批任务内生成的 revision 保持真实构建源。

|本地版本|完整 Image ID|字节 / 层 / 包|本次交付构建 ms|
|---|---|---|---:|
|securellm-gateway:native-dba0d2236f6a|`sha256:0baee63697057339a168851ee58ad17868f08ed197a5162af6d3d724deaeb23e`|230238349 / 8 / 15|663.678|
|securellm-gateway:hybrid-dba0d2236f6a|`sha256:aaf386c937fe5c68b525d6eddbb7aea27fa27374106eadc26ac83843066d5720`|507778814 / 8 / 67|4445.619|
|securellm-evaluation:dba0d2236f6a|`sha256:8dfee8ead0db7a465b6325f5f97d9acd7e7624648fdb9051a537666c704f171f`|508148256 / 12 / 67|650.285|

旧 Native 230455670 字节、9 层，基础占约 91.47%。去掉运行目录中的安装清单后减少 217321 字节。两种服务仅有应用、配置和环境，评测额外带 CLI、v1 数据、锁及元数据。开发组未启用。新增 evaluation 组直接声明已锁定的 HTTPX，依赖版本未修改。[体积分析](docker-image-optimization.md)与[文件、包清单](../experiments/phase-3.3/dependency-comparison.json)给出细节。

## 服务与资源

|项目|Native|Hybrid|
|---|---:|---:|
|回环 HTTP 两轮|22/22、22/22|24/24、24/24|
|预期配置失败|5/5|5/5|
|每轮事件|75，v2|104，v3|
|创建、Running 中位 ms|65.187、160.644|58.767、152.555|
|HTTP、Healthy 中位 ms|697.568、1313.334|1278.174、2428.479|
|停止中位 ms|298.506|377.214|
|空闲、请求窗口 CPU %|0.18、1.04|0.25、1.46|
|空闲、请求窗口 MiB|37.86、37.68|66.26、66.26|

同为 1 CPU、1 GiB，三次新建，均正常退出且无 OOM，单次快照各见 1 PID。另测 512 MiB 的 Native，22 项通过。真实 ARM64 NeMo Guardrails 0.25.0 在断网检查中初始化 IORails，网关验证输入和输出两个额外教学标记及审计。两个模式分别对照同模式宿主，均无差异。[服务证据](../experiments/phase-3.3/behavior-parity.json)包含标准化响应与事件摘要。检查了认证、额度隔离、重启、重建、停止与端口释放。

## 评测与历史

Network none，HTTPX ASGI，容器独立导出与复核。数据集 security/v1，60 条独立合成样本，SHA-256 `6f27470e6c9041f37e1dfa34194e14d0e3f6fc28537e01678dc7b719085d13a3`。两个 both 任务从创建到结束分别 1388.784、1268.188 ms。每轮每模式有效 60、契约 60、历史一致 60。业务标签 Native 50、Hybrid 60，差异来自预置教学标记。各自 Mock 调用 55、50，NeMo 事件 0、100。两轮严格复现，跨历史环境仅放行列出的条件差异，复核观察与指标。原始 stats 窗口未捕获短任务，另测进程 ru_maxrss，Native 54388、Hybrid 85832、both 86056 KiB。[耗时](../experiments/phase-3.3/evaluation-validation.json)与[逐模式摘录](../experiments/phase-3.3/evaluation-comparison.json)分别保存。

## 构建实验、问题与修正

首次断网重装因挂载中找不到 pydantic-core 退出，随后显式预热，改变 RUN 参数并强制验证安装实际执行。Native 两次断网通过，耗时 332.898、318.368 ms。三次注释增量均命中安装层，中位 642.568 ms。三个目标新缓存分别 2425.709、338281.854、166430.627 ms，同输入中位 223.012、794.546、815.188 ms。基础镜像已在本机，网络下载条件不同。[缓存方法与原值](docker-build-cache.md)记录限制，未据此推算跨版本加速比。

## 工程验收

基线默认、增强、专项为 359、377、18。新增 30 项离线测试并适配旧 Native 工具用例，默认 389、增强 407、SDK 18、Docker 离线子集 64。测试集合重叠。uv 锁、两套依赖检查、Ruff 检查和格式、Shell 语法、历史双轮归档、基础设施 14 项分别验证。CI 仅覆盖既有默认环境，本机 Docker 与 SDK 证据独立保存。

[独立复建](docker-reproducibility.md)对每个目标各做两次。包版本、输入、应用文件、配置字段及行为相同，文件层、ID 和虚拟环境目录时间戳不同。无法据此判定单一根因。未实现完整制品字节一致。三组测试的临时容器与试验标签按归属回收，保留版本化正式镜像及历史 Native，未全局清缓存。

## 集成与后续

[PR #10](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/10) 以 main 为目标。[实验归档 901413d](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/901413d) 与文档 fdb4ab2 均在首次提交范围内。[首次 CI](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/48951079594) 通过。后续仅补充集成记录，最终 Head、合并提交及检查以 [PR 检查](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/10/checks)和 [main 工作流](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/workflows/ci.yml?query=branch%3Amain) 为准。

本次只覆盖 ARM64、本机回环与 Mock。未检验 AMD64、真实模型、多副本、生产密钥或跨容器 HTTP 评测。Phase 3.4 可复用三目标与回归入口，独立检查权限、文件系统和资源边界。本轮未开展该阶段。
