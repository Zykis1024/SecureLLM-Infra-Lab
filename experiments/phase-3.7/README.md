# Docker 最终验收证据

工具提交 **97c30715346a28a52b65349f8405f404ebde2b15**。时间戳使用 UTC，实验日期为上海时间 2026-12-13。每个运行从干净提交启动。此目录只归档脱敏结果，未包含本机状态、临时凭据和完整日志。

1. 从 [基线](baseline.json) 和 [失败及恢复](failure-handling.json) 开始。修复前运行属于不同提交，未纳入本轮性能汇总。
2. [来源](image-provenance.json) 关联三份 [组件清单](component-inventory/) 和 [SBOM](sbom/)。[构建 CSV](build-measurements.csv) 含原目录、干净克隆和两轮独立构建。独立构建禁用步骤缓存，缓存挂载仍可能命中。
3. [当前验收](current-workflow.json)、[独立克隆](fresh-clone-validation.json)、[历史验收](historical-workflow.json) 逐项保存命令与退出状态。clean 表示新克隆样本，pinned 使用历史镜像。first 与 repeat 为两轮 verify-final。
4. [实测命令](command-measurements.csv) 记录 Make 外层耗时，[步骤摘要](regression-summary.json) 记录 CLI 内层耗时。预期拒绝单独分组，成功不等于每种标签均正确。
5. [矩阵](acceptance-matrix.json) 对应归档切面，GitHub 远端状态应另查 PR。复现请按[运行指南](../../docs/docker-fresh-clone.md)执行。新提交会取得新 ID，不要覆盖此目录。
