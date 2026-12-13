# Phase 4.5 · 同树缓存实验

受信工具提交 ed5f02108e63e0c6ba7eee570e8185610d69abc4。用项目 Python 3.12 执行 `.venv/bin/python -I -B experiments/phase-4.5/verify.py`。不需要 Git、Docker、网络或原始 ZIP。验证文件集合、摘要、清单重建、两次不同作业、缓存消费、镜像映射、运行清理和反例。实验包不包含下载原件，不能独立证明平台签名或重新执行历史测试。

- [首次导出失败](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49069349153) 见 failure-recovery.json。修复后完成 [冷 A](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49070704713/attempts/1) 和 [暖 B](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49070704713/attempts/2)。
- baseline 保存原始计数与基线，regression 是工具版本机回归。cache-comparison 按 UTC 保存作业、对象和时差，artifact-roundtrip 记录上传元数据与下载摘要，build-evidence 摘录两轮和运行拓扑。controlled 是离线反例。manifest 覆盖其余文件。
- 时间字段按后缀区分秒和毫秒，平台步骤按秒。只有一对，分项有重叠，计费未知。详细解释见[报告](../../docs/phase-4.5-report.md)。最终 PR 与主线属于后续提交，结果见 [#20](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/20)。
