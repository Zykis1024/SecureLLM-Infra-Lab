# 工程命令与 API 参考

[中文首页](README.md) · [English](README.en.md) · [文档导航](docs/README.md)

本页保留 Phase 8.1 及更早的详细操作说明。新检出先使用首页的离线演示。复现历史实验时请核对对应提交、平台和镜像来源。独立服务需要配置合法身份，空的示例注册表会拒绝启动。

## DeepSeek API 接入

默认运行 Mock。使用已配置的本机密钥执行 `make deepseek-serve`，仅监听 `127.0.0.1:8017`。启动本身不调用模型。只有显式选择 `deepseek-flash` 的请求才会把通过检查的消息发送给 DeepSeek，可能产生费用。回复完整检查后才发送，包括 SSE。

用 `make test-deepseek` 跑离线测试，或按手册准备好 Docker 与 kind 后运行 `make deepseek-verify`。两者均不需要真实密钥。

[接入手册](docs/deepseek.md) · [验收报告](docs/phase-7-report.md) · [实测数据](experiments/phase-7/) · [120 问](docs/learning-phase-7.md) · [面试资料](docs/interview-deepseek.md)

## 可观测性与性能工程

在准备好的 Apple Silicon Docker Desktop 环境中，从干净提交运行 `make obs-up obs-bench`，打开 [Grafana 双网关看板](http://127.0.0.1:3000/d/securellm)。运行 `make obs-down` 回收。独立验收用 `make obs-verify`。仅需复算时运行 `make test-observability`。

[监控与压测手册](docs/observability.md) · [实验报告](docs/phase-6-report.md) · [原始样本](experiments/phase-6/preview.json) · [120 问](docs/learning-phase-6.md) · [面试资料](docs/interview-observability.md)

## Kubernetes 综合验收

已准备好环境时运行 `make kube-platform-verify`。一次建群完成资源配额、内部路由、Helm 发布、CPU 扩缩容和滚动恢复，再卸载并回收本轮资源。Docker Desktop 全程保持运行。首次执行按[准备与验收手册](docs/kubernetes-platform.md)配置。离线测试使用 `make test-kube-platform`。

[Helm Chart](deploy/helm/securellm/) · [实测报告](docs/phase-5.7-report.md) · [复算快照](experiments/phase-5.7/) · [120 问](docs/learning-phase-5.7.md) · [面试资料](docs/interview-kubernetes-platform.md)

## Kubernetes 滚动更新与可靠性

用 `make test-reliability` 运行离线专项测试。准备好本地环境后，运行 `make kube-reliability` 在临时集群中验证双副本更新、按修订回退、未就绪发布恢复和单 Pod 替换。客户端分别在五个操作窗口采样，开发集群保持原状。

[运行手册](docs/kubernetes-reliability.md) · [实测结果](docs/phase-5.3-report.md) · [原始观测](experiments/phase-5.3/) · [120 问](docs/learning-phase-5.3.md) · [面试复盘](docs/interview-kubernetes-reliability.md)

## Kubernetes 双网关开发环境

已启动时用 `make kube-status kube-smoke` 查看副本并经集群 DNS 验证 Native 和 Hybrid。首次部署请按[开发手册](docs/kubernetes-workloads.md)准备 Docker Desktop、kind 与镜像。执行 `make kube-up` 创建或恢复默认配置，`make kube-tune` 只调整 Native。结束后可用 `make kube-down` 回收该工作区的环境。单独演练用 `make kube-rehearse`。

[部署清单](deploy/kubernetes/) · [实测记录](docs/phase-5.2-report.md) · [离线复核](experiments/phase-5.2/) · [120 问](docs/learning-phase-5.2.md) · [面试复盘](docs/interview-kubernetes-workloads.md)

## Phase 5.1 单次本地 Kubernetes 验证

Apple Silicon 上启动 Docker Desktop，准备 Python 3.12、uv 和 kubectl。在干净检出里运行 `make setup-all test-kube`，随后运行 `make kube-prepare kube-doctor build-current kube-verify`。流程用单节点 kind 验证 Native 网关，经过真实 Service 请求、受控 Pod 替换、滚动更新和回滚后自动回收。没有常驻集群。

[操作手册与架构图](docs/kubernetes-local.md) · [实测记录](docs/phase-5.1-report.md) · [120 问](docs/learning-phase-5.1.md) · [面试复盘](docs/interview-kubernetes.md)

## CI/CD 综合验收

用 Python 3.12 执行 `make ci-history test-acceptance` 复核历史资料和联合验收逻辑，首次使用先运行 `make setup-all`。使用 `python3.12 -I -B experiments/phase-4.7/verify.py` 独立复算本轮归档。每次 CI 在两份制品分别验收后，按三个镜像目标核对源码、依赖和应用内容。外部发布保持关闭。

[复验手册与流程图](docs/ci-cd-acceptance.md) · [实测记录](docs/phase-4.7-report.md) · [120 问](docs/learning-phase-4.7.md) · [面试与简历](docs/interview-ci-acceptance.md)

## 隔离交付与回滚

当前软件版本 **0.1.0，未发布**。在项目根目录运行 `make version-check test-delivery` 或用 Python 3.12 离线执行 `python3.12 -I -B experiments/phase-4.6/verify.py`。完成 `make setup-all` 并确认本机可启动临时服务后，运行 `make delivery-preflight delivery-rehearsal`。三种镜像只进入临时回环仓库，CI 无 GHCR 写权限。演练使用合成数据，不接管已有服务。

[版本规则](docs/version-management.md) · [交付流程](docs/automated-delivery.md) · [审批边界](docs/release-approval.md) · [回退手册](docs/rollback-runbook.md) · [实验](docs/phase-4.6-report.md) · [120 问](docs/learning-phase-4.6.md) · [面试](docs/interview-versioned-delivery.md)

## CI 报告复验

使用项目 Python 3.12。已有默认环境可执行 `make test-ci-evidence ci-cache-plan`，仅复核已提交实验可执行 `.venv/bin/python -I -B experiments/phase-4.5/verify.py`。三个 Python 角色和三种容器继续完整验收，新增独立的制品下载与复验。只缓存特定公开依赖，镜像未发布。报告按 PR 三天、main 七天、手动一天申请留存。

[缓存策略](docs/ci-cache-strategy.md) · [如何下载与验证](docs/ci-artifacts-and-evidence.md) · [实测与限制](docs/phase-4.5-report.md) · [学习 120 问](docs/learning-phase-4.5.md) · [面试](docs/interview-ci-evidence.md)

A FastAPI lab with a default Mock backend, optional DeepSeek inference, synthetic evaluation, local Kubernetes and observability.

[快速开始](#quick-start) · [评测结果](#evaluation-results) · [容器环境验收](docs/phase-3.1-report.md) · [架构决策](docs/architecture.md) · [路线图](docs/roadmap.md)

## 开发状态与核心功能

|状态|能力|验证边界|
|---|---|---|
|已实现，已合入 main|认证、单进程限流、请求校验、双向检查、YAML 策略、结构化审计|本机回环、单 Worker、非流式 Mock|
|实验性，已合入 main|可选 NeMo IORails 与双模式评测|60 条预标注合成数据，仅验证确定性规则|
|已验证环境|Docker Desktop 4.102.0、Engine 29.10.1、Compose 5.8.1、Buildx 0.39.0、BuildKit 0.35.1|M5 上 Linux ARM64 两轮各 14 项，Compose 五服务按需编排|
|已验证应用|Native 与 Hybrid 网关镜像、独立 Evaluation、真实 HTTP 与审计对照|ARM64，单 Worker，合成样本|
|已验证运维|双环境、当前与历史镜像分离、双轮复建、五服务验收|本机共享引擎和缓存|
|本地已验证|单节点 kind、双模式开发集群、Helm、滚动恢复和 CPU HPA|本机实验，未验证多节点故障|
|本地已验证|Prometheus、Grafana、告警演练与合成负载|数据和环境见[可观测性手册](docs/observability.md)|
|小样本已验证|可选 DeepSeek Flash，JSON 与审核后 SSE|两次合成实测，日常集群与 CI 使用模拟后端|

## Docker 容器集成 · Phase 4.4

PR 和主线 CI 在同一个 Docker 作业中用第二轮镜像运行三种网关拓扑、内部客户端和断网读写任务。使用合成数据，动态端口只绑定回环。不会推送镜像。

在干净提交上运行 `make setup-all`、`make test-container-ci`，准备本机 Docker 后执行 `make ci-container-preflight` 和 `make ci-container-integration`。只核对已归档的证据可用 `.venv/bin/python -I -B experiments/phase-4.4/verify.py`。

[容器集成](docs/docker-container-integration-ci.md) · [契约](docs/container-integration-contracts.md) · [验收报告](docs/phase-4.4-report.md) · [120 问](docs/learning-phase-4.4.md) · [面试](docs/interview-container-ci.md)

## Docker 镜像自动化构建 · Phase 4.3

PR、push main 和手动 CI 在 Python 质量门成功后，在 Ubuntu AMD64 上执行 native、hybrid、evaluation 两轮构建。最终质量门检查同一提交和运行的结果。仅本地加载，未发布镜像。Mac 支持 Desktop ARM64。

从干净提交运行 `make setup`、`make test-docker-ci`，准备 Docker 后运行 `make ci-docker-preflight` 和 `make ci-docker-repro`。构建期间避免切换提交。

[构建手册](docs/docker-image-build-ci.md) · [镜像检查](docs/docker-image-verification.md) · [工具版报告](docs/phase-4.3-report.md) · [120 问](docs/learning-phase-4.3.md) · [面试材料](docs/interview-docker-ci.md)

## Linux 与持续集成 · Phase 4.2

macOS ARM64 与 GitHub 托管 Ubuntu AMD64 已通过同一套 Python 检查。使用 Python 3.12、uv 0.13.1、Git、Bash、GNU Make，在仓库根目录运行下列命令。Python 路径无需启动 Docker。

```bash
make setup
make ci-fast
make setup-all
make ci-full
```

[CI](.github/workflows/ci.yml) 接收 PR、push main 和手动运行，调用同一提交的 [Platform compatibility](.github/workflows/platform-compatibility.yml)。快速检查通过后独立验证默认和增强环境。Python Quality Gate 核对三个必要结果、来源及测试集合。工具版在 Mac 和 Ubuntu 通过默认 734、增强 752 项，含 18 项真实 SDK 测试。是否强制阻止人工合并取决于仓库规则。历史镜像与 current 管理仍要求本机 Desktop。

[门禁契约](docs/python-quality-gates.md) · [验收报告](docs/phase-4.2-report.md) · [120 问](docs/learning-phase-4.2.md) · [兼容矩阵](docs/platform-compatibility-matrix.md) · [命令清单](docs/makefile-platform-support.md) · [CI 路线](docs/ci-cd-roadmap.md) · [贡献规范](CONTRIBUTING.md) · [安全说明](SECURITY.md)

## 新检出快速开始 · Phase 3.7

本机 Apple Silicon、Docker Desktop、Git、GNU Make、Bash、uv 和 Python 3.12。获得仓库读取权限后，使用干净的已提交代码。首次下载需联网。参见[新克隆指南](docs/docker-fresh-clone.md)。

```bash
git clone https://github.com/Zykis1024/SecureLLM-Infra-Lab.git
cd SecureLLM-Infra-Lab
make setup-all
make doctor-python
make build-current
make doctor-current
make up-current-dual
make ports
make health
make logs TAIL=30
make down
```

单网关将启动行替换为 `make up-current-native` 或 `make up-current-hybrid`。浏览器使用 ports 返回的回环地址访问 /docs。当前标签只在本地，切换提交后重新构建。仅运行合成数据。

|下一步|入口|
|---|---|
|快速检查或完整 Python 测试|`make verify-fast` 或 `make verify-python`|
|独立双网关联调与离线评测|`make integration-current` 和 `make evaluate-current`|
|当前容器验收|`make verify-current`|
|当前验收加独立复建|`make verify-final`，需要构建来源或缓存|
|原始镜像复现|`make verify-historical`，需要保留历史镜像|
|清理当前引用|先 `make down` 再 `make clean-current`|
|所有 75 个入口|`make help`|

[工程地图](docs/docker-engineering-overview.md) · [工作流选择](docs/docker-workflows.md) · [镜像来源](docs/docker-image-provenance.md) · [供应链](docs/container-supply-chain.md) · [验收矩阵](docs/docker-acceptance-matrix.md) · [故障恢复](docs/docker-recovery.md) · [阶段报告](docs/phase-3-final-report.md)

## 历史镜像与运维入口 · Phase 3.6

在仓库根目录使用 GNU Make、Bash、Git、uv 和 Python 3.12。macOS ARM64 使用本机 Docker Desktop。先完成[工具准备](docs/environment-management.md)。

```bash
make help
make setup-all
make doctor-python
make verify-fast
```

需要一次性试建时，在干净提交上用 `make dev-check` 独立构建、验证并移除当前源码的三个临时目标。需要 Desktop、基础镜像和依赖来源或缓存。它不会留下历史服务所需的固定标签。`make images` 查看缺项。历史复现与下列常驻服务要求[原始镜像](experiments/phase-3.3/build-manifest.json)和匹配的构建输入，`make build` 在核验成功后返回 REUSED。

```bash
make doctor
make up-dual
make status
make ports
make health
make logs TAIL=30
make stats
make down
```

|需要做什么|从哪里开始|
|---|---|
|查找命令与日常开发|make 或 make help。用 make check、make test 检查默认开发环境|
|代码质量与测试|make lint、make format-check、make compile，主动改写格式才用 make format。make test-all 运行双环境|
|镜像与编排|make inspect 核对实际运行包，make compose-validate 检查配置。默认 make up 为 Native，增强模式用 make up-hybrid，切换前 make down|
|运行和诊断|make restart 或 make recreate 后重新 make ports。健康看 HTTP 和容器状态，日志仅显示事件计数，资源为单次采样|
|评测与集成|make reproduce 对照历史，make evaluate 执行断网评测，make integration 验证内部 HTTP|
|自动验收与清理|make verify 汇总 Python、Docker、Compose，输出本地 JSON。先 make clean-dry-run，再按需 make clean，仅处理匹配的字节码|

[全部目标](Makefile) · [实机手册](docs/operations-runbook.md) · [排障](docs/troubleshooting.md) · [验收记录](docs/phase-3.6-report.md) · [100 问](docs/learning-phase-3.6.md)

下方保留独立入口。同一手动项目只使用创建它的入口管理。此处的历史容器入口仅用于本机 Mock 实验。当前云端适配器另见[接入手册](docs/deepseek.md)。

## Docker Compose · 单机多服务

[compose.yaml](compose.yaml) 在默认模式下不启动任何服务。macOS ARM64 需运行 Docker Desktop，并准备下文的两套 Python 环境及[三份本地正式镜像](experiments/phase-3.5/image-provenance.json)。入口使用版本化标签并检查历史镜像 ID 与构建输入。首次使用若缺少对应产物，需从原构建提交 `dba0d22` 按 [Docker 构建流程](docs/docker-native-image.md)准备并核验，其他提交的新构建不会自动替代。不会从镜像仓库拉取本项目应用。

```bash
./scripts/docker/compose.sh validate
./scripts/docker/compose.sh up dual
./scripts/docker/compose.sh status
# 在打印的回环地址后加 /health 或 /docs，观察后关闭
./scripts/docker/compose.sh down
```

|服务|profile|用途|
|---|---|---|
|gateway-native|native|本地规则，单独使用 `up native`|
|gateway-hybrid|hybrid|NeMo 0.25.0，单独使用 `up hybrid`|
|integration-client|integration|通过项目桥解析服务名，访问内部 8000，检查后退出|
|evaluation|evaluation|断网批任务，将报告写入独立卷|
|evaluation-reader|review|只读重验，导出后临时卷回收|

启动器生成一次性合成身份，只向网关注入摘要配置，自动发起聊天测试。手动模式不提供可复用的聊天凭据。通过运行状态、回环 HTTP 与镜像健康检查后才运行客户端。双服务使用两个动态回环端口，计数各自独立。每项以 65532 身份运行，根只读，限 1 CPU、1 GiB、128 PID。

`./scripts/docker/compose.sh evaluate` 验证卷跨 down 保留，`./scripts/docker/compose.sh verify` 自动完成对照与清理。单网关与双网关内部通道合计 184/184 契约一致，含预期拒绝。三次双服务启动的健康中位数 1.510 秒，仅代表本机短样本。详细见[验收报告](docs/phase-3.5-report.md)、[证据](experiments/phase-3.5/)与[80 问](docs/learning-phase-3.5.md)。

[基础](docs/docker-compose-fundamentals.md) · [架构](docs/docker-compose-architecture.md) · [模式](docs/docker-compose-profiles.md) · [网络](docs/docker-compose-networking.md) · [存储](docs/docker-compose-storage.md) · [生命周期](docs/docker-compose-lifecycle.md) · [运行配置](docs/docker-compose-runtime.md) · [测量](docs/docker-compose-benchmarks.md)

## Container Runtime Security · Linux ARM64

|状态|能力与证据|
|---|---|
|Verified|[运行配置](docs/docker-runtime-configuration.md)分 baseline 与 hardened。两组非 root，加固组[丢弃全部能力](docs/docker-least-privilege.md)、禁止获得新权限、[只读根和独立临时写入](docs/docker-readonly-filesystem.md)，[预算](docs/docker-resource-management.md)为 1 CPU、1 GiB 和 128 个任务|
|Verified|[运行核验](experiments/phase-3.4/runtime-validation.json)覆盖 28 次观测、916 个字段比较。每组 Native 44/44、Hybrid 48/48 与宿主一致。离线评测两轮 240 对模式输出一致，复用 60 条合成数据|
|Partial|[组件与 SBOM](docs/docker-component-inventory.md)三份 CycloneDX 1.6 通过 Schema 校验，覆盖应用、解释器、Python 和 Debian 包。未做完整文件级清点|
|Not Verified|AMD64、真实模型和并发容量。[运行对照](docs/docker-runtime-benchmarks.md)每组仅三次启动，批任务资源快照缺测|
|Verified|[Compose 编排以及跨容器 HTTP](docs/docker-compose-networking.md)|

[运行安全](docs/docker-runtime-security.md) · [验收报告](docs/phase-3.4-report.md) · [实验归档](experiments/phase-3.4/) · [60 问](docs/learning-phase-3.4.md)

## Multi-stage Docker Build · Linux ARM64 已验证

[统一 Dockerfile](Dockerfile) 从固定摘要的 Python 3.12 Slim 构建三个目标。uv 只在构建时使用。网关沿用单 Worker 和 Mock，评测容器执行 CLI 后退出。

|目标|本机镜像|大小 MiB|验证结果|
|---|---|---:|---|
|[Native Gateway Image](docs/docker-native-image.md)|securellm-gateway:native|219.57|15 个包，宿主与容器 44/44 一致|
|[Hybrid Gateway Image](docs/docker-hybrid-image.md)|securellm-gateway:hybrid|484.26|67 个包，真实 NeMo 0.25.0，48/48 一致|
|[Evaluation Image](docs/docker-evaluation-image.md)|securellm-evaluation:latest|484.61|67 个包，断网复现双模式 60 条样本|

### Docker Quick Start

在已启动的本机 ARM64 Docker Desktop、干净工作树和 Python 3.12 下执行。以下同步准备宿主测试环境。首次构建需要网络，镜像只保留在本机。仅需基础模式时，执行第一条同步后使用 `./scripts/docker/build-native.sh`。

```bash
uv sync --locked --no-build --python 3.12
UV_PROJECT_ENVIRONMENT=.venv-nemo uv sync --locked --no-build --extra nemo --python 3.12
./scripts/docker/check-environment.sh
./scripts/docker/build-images.sh all
for target in native hybrid evaluation; do
    "./scripts/docker/inspect-$target.sh" || exit 1
    "./scripts/docker/test-$target.sh" || exit 1
done
```

如本机保留了 [Phase 3.3 正式镜像](experiments/phase-3.3/build-manifest.json)，可跳过构建，直接执行下面的运行对照。第一条仅需默认 Python 环境。其余命令会检查固定镜像 ID，新克隆仓库后从其他提交构建的镜像无法直接替代这组历史样本。

```bash
./scripts/docker/runtime.sh validate
./scripts/docker/runtime.sh test all
./scripts/docker/runtime.sh compare all
./scripts/docker/runtime.sh inventory all
```

### 验证与复现

- [本地手动运行](docs/docker-runtime.md) · [工具和退出状态](scripts/docker/README.md) · [HTTP 对照方法](docs/docker-behavior-parity.md)
- [多阶段构建](docs/docker-multi-stage-build.md) · [BuildKit 缓存](docs/docker-build-cache.md) · [镜像体积](docs/docker-image-optimization.md)
- [复建层次](docs/docker-reproducibility.md) · [测量方法](docs/docker-image-benchmarks.md) · [实测数据](experiments/phase-3.3/) · [验收报告](docs/phase-3.3-report.md) · [60 问](docs/learning-phase-3.3.md)

三次新建到 HTTP 首次成功的中位数分别为 697.568 和 1278.174 ms，仅描述本机。旧版 [Native 报告](docs/phase-3.2-report.md)保留历史参照。

## Docker 环境验证

Docker Environment Verified

在 macOS ARM64 上启动 Docker Desktop 后，可分别执行只读检查和隔离验证。第二条会按需下载三个官方镜像，使用临时容器、卷、网络和回环端口。正式应用镜像由上面的独立脚本验证。

```bash
./scripts/docker/check-environment.sh
./scripts/docker/smoke-test.sh
```

[环境准备](docs/docker-environment.md) · [Apple Silicon](docs/docker-apple-silicon.md) · [验证手册](docs/docker-validation.md) · [双轮证据](experiments/phase-3.1/) · [45 问](docs/learning-phase-3.1.md)

## 系统架构与安全处理顺序

```mermaid
flowchart TD
    C[本机客户端] --> G[FastAPI 请求 ID]
    G --> A[身份认证与限流] --> V[校验消息] --> I[原生输入检查]
    I -->|native| M[模型适配器与 Mock]
    I -->|hybrid| NI[NeMo 输入] --> M
    M --> O[原生输出检查]
    O -->|native| R[返回响应]
    O -->|hybrid| NO[NeMo 输出] --> R
    A & I & O & NI & NO -.-> L[脱敏审计元数据]
    T[评测器] --> G
    R & L --> D[逐例核对与配对指标]
```

图中展示成功路径。任一检查拒绝即终止后续处理。详见[异常路径和时序](docs/architecture.md)。应用采用 Python 3.12、FastAPI、Pydantic 和 Uvicorn，uv 锁定依赖，pytest 与 Ruff 执行测试和代码检查。

|目录|职责|
|---|---|
|[app](app/)|[访问控制](app/access/)、[内容策略](app/security/)、[审计](app/observability/)与应用工厂|
|[config](config/)|原生策略与可选 NeMo 标记|
|[datasets](datasets/) · [evaluation](evaluation/) · [experiments](experiments/)|版本化数据、评测程序、脱敏结果与复核依据|
|[tests](tests/) · [integration](integration/)|默认测试、回环验证与真实 SDK 集成测试|
|[docs](docs/)|验收、设计、操作指南与学习资料|

**接口变更**　`POST /v1/chat/completions` 现在要求 `Authorization: Bearer <API_KEY>`。JSON 请求与成功响应格式保持不变。旧客户端必须补充认证头。仅使用合成数据，在回环地址运行单个 Worker。Mock 会回显未命中规则的内容，切勿使用真实个人信息或第三方密钥。

## 内容检查模式

|模式|运行环境|检查顺序|
|---|---|---|
|native（默认）|Python 3.12，无需 NeMo|原生输入 → Mock → 原生输出，审计 v2|
|hybrid（显式启用）|额外安装 nemoguardrails 0.25.0|原生输入 → IORails 输入 → Mock → 原生输出 → IORails 输出，审计 v3|

两种模式都先认证、限流、校验请求。原生规则检查全部角色，执行脱敏和拒绝。NeMo 使用本地确定性正则检查已处理的最后一条 user 消息和最终 assistant 回复。拒绝立即结束，检查故障返回 503。当前只验证合成标记，不推断真实内容的语义风险。

## Quick Start

在仓库根目录准备 Python 3.12 和 [uv](https://docs.astral.sh/uv/)。首次同步需要 PyPI 或完整缓存。

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -m pytest -q -W error
.venv/bin/python -m tests.live_access
.venv/bin/python -m tests.live_audit
```

两个真实 HTTP 验收入口在 macOS 上采用临时目录、动态回环端口和隔离的随机测试身份，需要本地端口监听权限。结束时自动停止临时进程并清理文件。前者覆盖认证、拒绝、恢复和并发，后者覆盖全部原有策略和固定输出场景。没有预置可登录的密钥。

### 在一个临时服务中试一次成功请求

以下命令生成本次专用身份，客户端在内存中添加请求头，服务端只接收摘要配置。代码会核对审计事件并关闭临时服务。

```bash
.venv/bin/python - <<'PY'
from tests.live_access import A, instance, post
with instance(3, 10) as (client, expected):
    rid, record = post(client, A, "你好")
    expected[rid] = record
    print("Request ID", rid, "HTTP", record[1], "Remaining", record[2])
PY
```

预期为 200，回复文本 `Mock: 你好`，剩余额度 2。`post` 会检查回复内容。普通聊天的 JSON 形如

```json
{"model":"mock","messages":[{"role":"user","content":"你好"}]}
```

### 在独立环境启用 NeMo

已在 macOS ARM64、Python 3.12.15 上验证。以下命令保留默认 .venv。首次安装需从 PyPI 获取 wheel，检查期间无需模型、GPU 或云端 API。

```bash
UV_PROJECT_ENVIRONMENT=.venv-nemo uv sync --locked --extra nemo --no-build --cache-dir .uv-cache --python .venv/bin/python
.venv-nemo/bin/python -m pytest -q -W error tests integration
.venv-nemo/bin/python -m pytest -q -W error integration -m nemo
.venv-nemo/bin/python -W error -m tests.live_nemo
```

最后一条命令自动使用两套临时服务配置和一个故障注入实例，打印经过筛选的事件与计数。对照用例中，普通合成消息在两种模式下均返回 200。输入含 `[DEMO_NEMO_INPUT_BLOCK]` 或固定模型独立回复含 `[DEMO_NEMO_OUTPUT_BLOCK]` 时，默认规则返回 200，混合模式返回 403。仅使用合成数据。

## Configuration · 独立服务

按[认证手册](docs/authentication.md)在本机设置服务端摘要注册表。缺少有效配置时，默认应用会在启动前停止。`.env.example` 只展示变量名称，不会自动加载。

|变量|用途|
|---|---|
|`SECURELLM_API_KEY_DIGESTS`|必填，逻辑调用者 ID 到 SHA-256 校验摘要的 JSON 映射|
|`SECURELLM_RATE_LIMIT_REQUESTS`|每个调用者的窗口额度，默认 60|
|`SECURELLM_RATE_LIMIT_WINDOW_SECONDS`|窗口长度，默认 60 秒|

```bash
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

启动混合模式时先完成同一套身份初始化，在上面的独立服务命令与以下命令中选择一个。模式和超时在创建应用时读取。混合模式要求有效 [markers.yaml](config/nemo/markers.yaml)，缺失 SDK 或配置将终止启动。

```bash
SECURELLM_GUARDRAILS_MODE=hybrid SECURELLM_GUARDRAILS_TIMEOUT_SECONDS=2 .venv-nemo/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

运行模式默认 native，超时默认 2 秒，范围为 (0, 60] 秒，分别用于异步启动及每次额外检查。使用默认启动命令并取消模式变量即可恢复原生模式。

另开终端测试公开健康检查和缺失认证的聊天请求。前者返回 `{"status":"ok"}`，后者返回 401，包含 `WWW-Authenticate: Bearer` 与 `X-Request-ID`。

```bash
curl --noproxy '*' -i http://127.0.0.1:8000/health
curl --noproxy '*' -i -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"你好"}]}' \
  http://127.0.0.1:8000/v1/chat/completions
```

[Swagger UI](http://127.0.0.1:8000/docs) 和 [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) 可直接查看。Swagger 中选择 **Authorize → BearerAuth**，仅输入本项目临时测试值，执行完后 **Logout**，不要复制附带凭据的命令或截图。浏览器资源可能需要联网。用完按 Ctrl+C 关闭服务。

## API Reference · 行为与错误

默认实例只接受 `model=mock`、`stream=false`，两项均可省略。显式启用 [DeepSeek](docs/deepseek.md) 后还可请求已配置的模型。云端路径允许审核后 SSE，序列化上游请求限 16 KiB。`messages` 允许 1–32 条，每条仅有 role 和 content，角色为 system、user 或 assistant，最后一条必须为 user。正文去掉首尾空白后为 1–4096 个字符。当前没有整个 HTTP 请求的字节数上限。

默认策略 1.0.0 先检查所有角色的 `[DEMO_BLOCK]`，对 example.com、example.org、example.net 模拟邮箱和两种五位演示编号执行替换。输出阶段独立处理模型新生成的字段，遇到 `[DEMO_OUTPUT_BLOCK]` 返回 403。替换示例为 `demo@example.com` → `[EMAIL]`、`DEMO-CUSTOMER-12345` → `[CUSTOMER_ID]` 和 `DEMO-PRIVATE-12345` → `[PRIVATE_ID]`。更改 [YAML](config/security.yaml) 后重启生效。

|HTTP|error.code|处理|
|---|---|---|
|400 / 422|invalid_json / invalid_request|通过准入后解析和校验失败|
|401|invalid_api_key|认证缺失或无效，不消耗额度|
|403|input_policy_blocked / output_policy_blocked|内容策略拒绝，已消耗额度|
|404 / 405|http_error|未知路径或不支持的方法|
|429|rate_limit_exceeded|保留额度状态，按 Retry-After 秒数等待|
|500|internal_error|发送响应前的其他内部异常|
|502 / 504|model_error / model_timeout|模型调用失败或超时|
|503|authentication_unavailable / rate_limit_unavailable|认证或额度组件不可用，停止处理|
|503|input_check_failed / output_check_failed|内容检查不可用，停止处理|
|503|budget_exhausted / model_*|云端预算或服务暂不可用，详见[排查说明](docs/deepseek.md)|

认证成功并完成额度判定后，`X-RateLimit-Limit`、`X-RateLimit-Remaining` 表示本项目的窗口上限和判定后余额。一次准入只扣一次，模型重试不另扣。429 示例响应体如下。

```json
{"error":{"code":"rate_limit_exceeded","message":"Too many requests. Please retry later."}}
```

用响应头 `X-Request-ID` 在 JSON 行中关联身份、额度、输入、输出及完成阶段。服务端逻辑 `client_id` 可跨请求复用。认证拒绝事件无可信身份。禁止在日志中保存凭据、摘要及消息正文。

## Evaluation Results

60 条预标注样本包含 20 条普通消息、20 条虚构敏感字段、20 条教学标记。每类一半检查输入，一半独立检查输出。评测器通过 ASGI 调用现有应用，按审计与模型边界核对动作，按样本 ID 配对。两轮独立执行结果一致。

|公共标签|原生|混合|
|---|---:|---:|
|三分类正确|50/60|60/60|
|完整脱敏正确|20/20|20/20|
|模式契约通过|60/60|60/60|

![合成集上的配对分类指标](experiments/phase-2.6/figures/metrics.svg)

十条差异全部来自 NeMo 专属教学标记。实际效果受出题配额影响，无法外推真实内容安全能力。[Phase 2.7](docs/phase-2.7-report.md) 已在主线复核。

### 复现方法

按上文准备两个开发环境后，在项目根目录运行。输出路径须为新目录。

```bash
.venv/bin/python -m evaluation validate
.venv-nemo/bin/python -m evaluation run --mode both --output artifacts/demo
```

[实验验收](docs/phase-2.6-report.md) · [主轮与复验](experiments/phase-2.6/README.md) · [样本标注](datasets/security/v1/README.md) · [复现手册](docs/security-evaluation.md) · [指标定义](docs/evaluation-metrics.md) · [32 问](docs/learning-phase-2.6.md)

## 自动化测试与开发流程

```bash
uv lock --cache-dir .uv-cache --check --offline
uv pip check --cache-dir .uv-cache
.venv/bin/ruff check app tests integration evaluation
.venv/bin/ruff format --check app tests integration evaluation
.venv/bin/python -m pytest -v -W error
```

Phase 2.7 时，默认、增强、NeMo 专项测试分别通过 558、576、18 项，集合存在重叠。另用增强环境执行 `.venv-nemo/bin/python -W error -m tests.live_evaluation` 复核真实 HTTP。双轮实验对照见[复验证据](experiments/phase-2.7/)。

从最新 main 创建短期分支，先完成本地验证，再提交 PR。[基础 CI](.github/workflows/ci.yml) 运行默认与增强环境检查，回环验证另行执行。详见[贡献流程](CONTRIBUTING.md)与[集成记录](docs/git-integration-plan.md)。

## 文档索引

- [变更记录](CHANGELOG.md) · [Phase 2 技术总结](docs/phase-2-summary.md) · [Git 工作流](docs/git-workflow.md) · [学习 35 问](docs/learning-phase-2.7.md)
- [Phase 2.5 验收报告](docs/phase-2.5-report.md) · [NeMo 手册](docs/nemo-guardrails.md) · [兼容性与依赖](docs/nemo-compatibility.md) · [安全引擎](docs/security-engine.md)
- [Phase 2.4 验收报告](docs/phase-2.4-report.md) · [Phase 2.3 基线](docs/phase-2.3-report.md) · [环境](docs/verification.md)
- [认证](docs/authentication.md) · [限流](docs/rate-limiting.md) · [内容策略](docs/policy-configuration.md) · [审计](docs/audit-logging.md)
- [架构](docs/architecture.md) · [安全边界](docs/security.md) · [学习](docs/learning.md) · [AI 开发记录](docs/ai-development-log.md) · [路线图](docs/roadmap.md)

## 局限、安全与后续计划

网关默认使用 Mock。云端调用需显式选择，推理内容将发往服务商并可能按量计费。现有规则面向合成数据，审计采用尽力写入。尚未提供生产密钥托管、完整身份生命周期、分布式额度或持久化审计。请勿直接对公网开放。反馈见[安全说明](SECURITY.md)，后续计划见[路线图](docs/roadmap.md)。
