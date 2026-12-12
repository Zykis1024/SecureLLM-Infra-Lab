# Phase 3.5 · Docker Compose 验收报告

**2026-12-13，上海。** 在 `infra/docker-compose-orchestration` 上，从 main `c70f727` 出发，以干净的 `6e757f6` 正式测量，[实验归档](../experiments/phase-3.5/)为 `d4ec116`。Mac M5、24 GiB、macOS 27.2.1、Docker Desktop 4.102.0（初始关闭）、Engine 29.10.1、Compose 5.8.1、linux/arm64。Desktop 虚拟机 10 CPU、8319430656 字节内存。实际运行日期按上海时区，环境记录为 UTC。

## 交付边界

[入口配置](../compose.yaml)用锚点共享 Runtime Policy，五个 profile 覆盖两种常驻网关、离线写入、只读复核和短客户端。默认空集。独立工程名随机生成，用 Compose 标签与项目标签双重核验。网关镜像与评测镜像复用 `dba0d22` 的产物，已逐一核对 [ID、输入摘要、平台和包数](../experiments/phase-3.5/image-provenance.json)。客户端复用评测镜像和两份只读源码。没有新增构建、依赖、发布或应用接口。

启动器限制继承变量，临时身份不入库。原策略摘要 `114af031333f828aeade396f0b8ba32f6b7ec20d50b4c61e48db0227ee9f689b`，源 YAML 和脱敏展开摘要见[环境](../experiments/phase-3.5/environment.json)。核验 44 次、1396 个字段，含同一容器重复观察。UID/GID 65532，非特权，移除全部能力，禁止新增权限，根只读，/tmp 为 64 MiB 受限 tmpfs。每项限 1 CPU、1 GiB、128 PID，停止宽限 15 秒。长驻任务另查进程，短任务依靠退出检查及配置，读卷任务还检查实际权限。

## 服务发现与行为

[宿主协调](docker-compose-architecture.md)等待运行、回环 HTTP 和健康探针，再让独立客户端访问项目桥内的服务名和 8000 端口。11 次解析匹配实际目标，其中 3 次在替换后单独探活。两轮契约结果如下。

|比较对象|Native|Hybrid|
|---|---:|---:|
|宿主进程与 Compose 单服务|44/44|48/48|
|3.4 加固历史与本次单服务|44/44|48/48|
|回环与跨容器，含双服务|88/88|96/96|
|单服务与双服务|44/44|48/48|

不同对照复用同一批请求。内部 184 次含 160 组聊天审计，另有健康和文档。认证、配额、输入输出检查、真实 NeMo Guardrails 0.25.0 IORails 和审计均保持预期。仅验证预设规则。[首轮双服务清单](../experiments/phase-3.5/service-inventory.json)记录 Native 和 Hybrid 的发布端口分别为 63579、63580。日志中 access 行的 63609、63625 属于另起的宿主 Python 对照进程。第三轮 Native 替换时从 63853 变为 63916，Hybrid 保持 63854、相同 ID 和启动时间。同一身份在一个进程已触发 429 时仍能在另一个进程获得 200。

## 生命周期与存储

三种拓扑均检验重复 up、定向 stop、start、restart 和强制替换，双服务只操作 Native。stop 后端口释放，重启后同 ID、重新允许首次请求，替换后 ID 改变。第三轮三个配额实验从首次请求至重启后再次限流分别为 1721.683、1756.697、1743.266 ms，均在三秒内。九组网关最终退出码均为 0。23 个短任务退出 0，未记录 OOM。10 个项目均核验无残留。

[离线作业](docker-compose-storage.md)断网校验 v1 60 条，单模式后独立双模式两轮，命令耗时 1247.681 和 1261.401 ms，不含另行导出。每轮每个模式契约均 60/60，Native 标签 50/60、Mock 55 次、NeMo 0，Hybrid 标签 60/60、Mock 50 次、NeMo 100 个阶段事件。两轮 240 对历史输出一致。UID 65532 在卷的 /var/tmp 下建立独立目录，删除写入容器、普通 down 和第二轮之后均复核第一轮。58 份文件逐一校验后保留本地导出和版本化摘要，删除临时卷。

## 检验与限制

`./scripts/docker/compose.sh verify` 之外，手动 up dual、status、down 已互相验证。默认 558、增强 576、NeMo 18、Docker 离线 140、Compose 离线 93、基础冒烟 14，集合重叠。锁文件、依赖、Ruff、编译、Shell、历史数据与双轮复现通过。离线测试曾因 HTTP 测试替身缺少上下文管理接口而失败，补齐替身后复测。未把预验收记录混入正式数据。

[启动和资源原始统计](docker-compose-benchmarks.md)使用三次启动，健康中位数约 1.369、1.463 和 1.510 秒，双服务短请求期两网关内存合计约 103 MiB。未测 AMD64、生产并发、高可用或真实推理。进程配额不共享，卷初始化依赖本机驱动，生产密钥和 Kubernetes 需要另行设计。可进入 3.6 统一运维入口设计，本阶段未实现该计划。

## 代码集成与资源复核

[PR #12](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/12) 的[首轮检查](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49009414219)通过。现有工作流在 Ubuntu 上验证默认 Python 环境，实机数据来自本地 ARM64，最终提交状态以 PR 为准。复核了服务选择、端口范围、启动与退出、临时身份处理、卷的读写归属及归档范围。三份历史 SBOM 均通过 CycloneDX 1.6 Schema 核验。

合并前完整回归结束时无 Compose 项目、容器、用户网络、卷或运行中构建。保留 3.2 原始标签和 3.3 三组正式引用。系统显示镜像 563.2 MB、构建缓存 6.081 GB。合并后再测 main，并在没有其他工作时恢复 Desktop 初态。

## 合并后复核

[最终 PR 检查](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49009530432)与[主线检查](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49009632883)均通过。`3edc792` 上重跑 10 个项目，逐轮请求记录与正式实验相等。复核发现报告初版误用宿主对照日志中的端口，现按实际发布记录更正。实验原始数据未更改。

[补测](../experiments/phase-3.5/supplement.json)覆盖正式运行、首次主线复跑和单独 evaluate 三个项目。每组导出 58 个文件，均与各自卷内摘要相符。按四个 run 命令的执行顺序，Native、Hybrid、双模式首轮、双模式次轮的中位耗时分别为 757.304、1235.889、1271.074、1268.343 ms。readers_ms 是六次只读命令耗时，包含重读，不包含宿主落盘时间。

补测历史 3.2 镜像两轮均 22/22。对 3.3 两个网关镜像沿用 3.4 加固设置，单独 Docker restart 到健康的单次耗时为 Native 1484.341、Hybrid 1475.327 ms。依次停止、移除、重建并启动到健康分别为 1535.824、1752.899 ms。使用与 Compose 相同的就绪判定。Compose 包含项目服务查找和归属核对，强制替换的操作顺序由 Compose 控制。差异只作本机参考。
