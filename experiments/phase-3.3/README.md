# Phase 3.3 · Linux ARM64 三目标验收证据

2026-12-12 在本机 Docker Desktop 采集。参见[验收报告](../../docs/phase-3.3-report.md)和[复测步骤](../../docs/docker-image-benchmarks.md)。本目录仅保存选定字段和合成场景的标准化结果。原始命令输出与临时生成文件不纳入版本库。

|文件|用途与比较方式|
|---|---|
|[environment](environment.json) · [baseline](baseline.json)|复原宿主、引擎和平台，固定上一阶段版本。旧版完整清单见[3.2](../phase-3.2/build-manifest.json)|
|[build-manifest](build-manifest.json)|按目标列出 Git 输入 SHA-256、生成物、基础摘要、构建 UTC 时间、最终标签与 ID。generated 与源码文件单列。没有 Registry 摘要|
|[image-comparison](image-comparison.csv) · [dependency-comparison](dependency-comparison.json)|本机 Size、层、应用文件清单和虚拟环境包版本。Native 的 nemo_version 为空，未安装|
|[build-measurements](build-measurements.csv) · [cache-observations](cache-observations.json)|delivery 是正式交付，independent 是独立重建，其余为缓存实验。input_sha256 指向源码文件清单摘要，modified_input 标出注释副本。缓存条件由 scenario 与目标对应。cached_steps 为 plain 中去重的 CACHED 编号数，total_steps 无稳定口径留空|
|[reproducibility](reproducibility.json)|同一实验源每目标两次构建，记录有序 DiffID、运行配置字段哈希、依赖、应用文件和标准化行为哈希|
|[startup-measurements](startup-measurements.csv) · [resource-observations](resource-observations.csv)|前者每种三次新建，后者记录重启实验前的三个窗口。时间为 ms，内存与 I/O 为字节，CPU 为百分比|
|[Native](native-validation.json) · [Hybrid](hybrid-validation.json) · [HTTP 对照](behavior-parity.json)|配置、生命周期、场景状态及事件摘要。逐轮断言 host 与 container 结构相同后，合并为 identical_host_and_container，保留差异列表|
|[Evaluation](evaluation-validation.json) · [评测对照](evaluation-comparison.json)|每项从创建到退出计时，export_ms 单列。null 为无导出或未采到快照，补测 Linux ru_maxrss 使用 KiB。独立运行与两轮 both 分列，样本不叠加|

正式镜像来自 dba0d22，脚本修正后的测量来自 3684496。两者仅相差基准脚本。每个目标的 Git 输入清单相同，评测镜像按各自源提交生成来源记录。不同来源间不能推断镜像相同。无全局清理，基础层预载，下载带宽与其他工作负载未控制。
