# Phase 4.1 · 兼容性证据

2026-12-13，Asia/Shanghai。JSON 与 CSV 原始时间为 UTC，命令表时间为每批开始时间。所有本机批次均在 macOS ARM64 执行。工具提交 550609dc7044571dc404592e5962d96801503ecb，树 4ac7ee360232810191a17df206cfa756257d654e。旧版本在 baseline.json 单列。每条 op 对应 make -s 加目标名，ms 为进程墙钟耗时，exit 为 Make 退出状态。内部 code、duration_ms 和 details 属于各项检查，空明细表示检查以退出状态判定。环境见 environment-*。timings 只采样轻量命令，完整回归不追求同一重复次数。

[远端记录](github-actions-validation.json)包含作业和步骤的 API 时间、检出 SHA 与筛选后的检查数据。首次 PR 的测试合并提交 dd0c4e891d1011d07403ba0ea0dc05fcf1f84d56 与工具提交及最终合并提交分别记录。历史十次运行仅用于基线，不推断实际检出。数据提交与文档提交发生在测量之后，最终 PR 和主线运行见 [PR #16](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/16) 和 [Actions](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions)。

Mac 容器操作使用 Desktop 4.102.0、Engine 29.10.1、BuildKit 0.35.1。ARM64 仅测 Debian 12 评测容器，用已提交的 scripts/ops 源码经标准输入运行 observed 和 measure，无网络、无仓库挂载，未单独计时。Linux AMD64 仅运行 Python 检查及本地端点只读探测。无原生 Linux ARM64 主机，无 Windows 支持，无 Linux Engine 管理或镜像交付。故障模拟见 failure-handling，原始日志和私有路径不入库。

[验收报告](../../docs/phase-4.1-report.md) · [状态定义](../../docs/platform-compatibility-matrix.md) · [完整命令](../../docs/makefile-platform-support.md) · [实验时长](performance-summary.json)
