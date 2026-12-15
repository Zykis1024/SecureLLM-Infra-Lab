# Phase 5 综合实验快照

从仓库根目录运行 `.venv/bin/python -B -m scripts.ops.platform_record`，需已安装项目默认依赖。脚本校验 [原始快照](observations.json) 的 SHA-256、固定提交和树，复核资源准入、两种模式、入口、直连限制、Helm 修订与卸载、扩缩容和五个故障恢复窗口。快照不是外部签名或新提交的准入证明。

- `scale.samples` 中 ms 为相对单调时钟毫秒，cpu_pct 为 HPA 相对申请值的平均百分比或空值，cpu_n 为纳核，memory_bytes 为字节。监测数据按采集时间标记，不能将重复查询视作额外采集周期。
- `scale.scales` 为匹配当前 HPA 身份的重设事件所报告的目标副本数去重集合。时间顺序以样本为准。节点数据为一次采样，峰值按负载阶段的 Native Pod 计算。
- `rollout.steps` 复用[滚动验收格式](../phase-5.3/)。滚动采样和 HPA 合成请求单独统计。
- `history` 记录本轮 Helm 修订。合成身份凭据、证书、kubeconfig 与请求头均不进入仓库。

[操作手册](../../docs/kubernetes-platform.md) · [实测报告](../../docs/phase-5.7-report.md)
