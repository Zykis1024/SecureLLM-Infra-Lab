# 滚动发布快照

从仓库根目录运行 `.venv/bin/python -B -m scripts.ops.reliability_record`。只使用标准库及仓库模块，无需集群。先核对 [原始数据](observations.json) 的 SHA-256 与固定源码身份，再核对五个窗口的版本、修订、端点、故障条件、恢复范围、采样时序、指标和清理结果。[实验报告](../../docs/phase-5.3-report.md)列出首轮数据。

每个样本依次记录相对开始时间、相对完成时间（毫秒）、get 或 chat，以及 A、B 或失败类别。每个窗口从自己的单调时钟原点开始。校验和用于检测归档变化，没有独立签名。归档来自实测提交，无法代替当前版本的重新运行。

在干净的本机检出按[手册](../../docs/kubernetes-reliability.md)运行 `make kube-reliability` 获取新快照。当前版本会在返回成功前针对本次源码重新验证原始样本。
