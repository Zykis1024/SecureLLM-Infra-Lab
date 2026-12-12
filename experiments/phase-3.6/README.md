# Phase 3.6 · 本地运维实验

2026-12-13，macOS ARM64。只包含合成实验摘要、运行标识与选定计数。不含原始应用日志、请求正文和身份材料。

|问题|证据|
|---|---|
|哪个版本产生了数据|[基线与最终文件摘要](baseline.json) · [工具与镜像](environment.json)|
|哪些入口可用|[命令清单](command-inventory.json) · [首次安装和已存在环境](setup-validation.json)|
|手动服务做了什么|[状态、网络、端口、重启、重建、已过滤日志](service-validation.json) · [资源快照](resource-observations.csv)|
|是否留下重复资源|[并发](concurrency-validation.json) · [重复工作流与并发停止](repeated-workflow.json) · [清理](cleanup-validation.json)|
|预期失败是什么|[三组非零退出与模拟范围](failure-handling.json)|
|对照是否一致|[HTTP、DNS、卷持久化与报告摘要](behavior-parity.json)|
|完整验收|[回归总表](regression-summary.json) · [最后一轮分步结果](full-verification.json) · [阶段时间](workflow-measurements.csv)|
|测量范围|[命令时间](command-measurements.csv) · [统计摘要](performance-summary.json) · [实验方法](../../docs/operations-benchmarks.md)|

formal、paired、supplement、controls 和 acceptance 在 53bbe56 上运行。bootstrap-regression、twice 与 repeat 在 4450bd9 上运行，变更仅涉及首次选择解释器与离线用例。baseline 中的文件散列以修复后版本为准。独立安装在临时目录内从零准备，未移除工作区虚拟环境。

sample 标注工作流轮次，同一轮可包含首启和重复操作。exit 是进程返回值，cli_code 是有结构化输出时最后一个检查的 code。预期非零会明确记录。耗时是本机观测值，内存与 I/O 为字节。重复执行的报告和临时 UUID 不要求逐字节相同，比较归属、结果和最终资源状态。复现入口见[手册](../../docs/operations-runbook.md)。
