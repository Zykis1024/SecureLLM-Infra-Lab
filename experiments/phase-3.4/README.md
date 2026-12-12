# Phase 3.4 · Linux ARM64 运行配置对照

正式采集使用干净工作树 `2f53b76`，配置与工具均来自该提交。镜像来自 [Phase 3.3 构建清单](../phase-3.3/build-manifest.json)，没有重新构建。[环境](environment.json)记录 UTC 时间，[开发前检查](baseline.json)与本轮重新执行的 baseline 分开。运行方式见[操作手册](../../docs/docker-runtime-configuration.md)。

## 如何独立复核

1. 先查看 [image-provenance.json](image-provenance.json)。三目标各有两次 compare 运行和一次 inventory 运行。用 `git show 2f53b76:config/docker/runtime.yaml | shasum -a 256` 对齐原始字节。配置的 JSON 投影见 [runtime-profiles.json](runtime-profiles.json)。
2. [运行核验](runtime-validation.json)按 run_id 和 operation 定位 28 次观测。通过的字段合并为 expected_equals_observed，每个键同时代表期望和观测。checks 只统计实际执行字段。process_observed 为 false 时没有 PID 1 样本。权限、文件系统和资源文件是同源摘录。memory_swap_bytes 单独记录，不计入检查数。
3. [启动](startup-measurements.csv)中 run_id 末尾为新建序号。每目标每组两轮请求、一次生命周期，共三次。按目标和组逐列排序取中位数。批作业只取 first、second 的均值作为两点中位数。差值为加固减基线，相对变化用基线作分母。[时长比较](runtime-comparison.csv)及[完整分布](performance-summary.json)单位 ms，百分比另列。[资源](resource-observations.csv)为三个阶段单点值，内存由 CLI 显示量折算成字节。
4. [HTTP](behavior-parity.json)按轮保留用例名和匹配后规范化对象的 SHA-256，算法见 [encoded](../../scripts/docker/images.py)。单请求时长、启动失败与重启见对应目标 validation 文件。只比较同一目标的同轮数据。批处理结果在 [evaluation-comparison.json](evaluation-comparison.json)，按 mode 对齐[历史](../phase-2.6/)逐案结果，独立运行的 ID 和环境允许不同。
5. [组件摘要](component-inventory/comparison.json)中的 inventory.json 对应 component-inventory 下同名目标的 JSON，cyclonedx.json 对应 sbom 下该目标。新生成的时间和序列号会变化，复核时比较镜像 ID 和组件名称、版本、架构。

[结果摘要](validation-summary.md) · [测量方法](../../docs/docker-runtime-benchmarks.md) · [验收报告](../../docs/phase-3.4-report.md)
