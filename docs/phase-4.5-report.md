# Phase 4.5 · 缓存、报告和独立复验

[PR #20](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/20) · [脱敏记录](../experiments/phase-4.5/README.md) · [缓存边界](ci-cache-strategy.md) · [七作业图和复验](ci-artifacts-and-evidence.md)

本报告固定在工具头 ed5f021，基线 6e989d1。A、B 同一个 PR 测试合并提交 d1a9bcd，树 e15da52，分别对应 [49070704713 第一次](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49070704713/attempts/1) 和 [完整重跑](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49070704713/attempts/2)。两次共 14 个不同作业 ID。最终 PR 和 push main 是独立验收，结果见 PR。没有推送镜像或部署服务。

## 冷暖对照

**观察到两类缓存复用，未观察到总耗时下降。** uv 预装从 1.63 秒降至 0.54 秒，构建器启动从 7.05 秒增至 12.02 秒。全流程从 343 秒增至 345 秒。

Ubuntu 24.04 AMD64、Python 3.12、uv 0.13.1，详细主机版本、核心数、空间与逐步骤计时见 [cache-comparison](../experiments/phase-4.5/cache-comparison.json)。A 两类均未命中，上传报告后在 trial-20 保存。B 在新作业恢复相同对象，通过 uv 双环境离线预装和首次 native 依赖步骤记录核对消费。其余安装仍需正常同步。

|观察项|冷 A|暖 B|B 减 A|相对 A|
|---|---:|---:|---:|---:|
|build_load_ms|52363.43|65598.7|13235.27|25.28%|
|builder_ms|7050.692|12015.01|4964.318|70.41%|
|cleanup_ms|2135.874|2097.104|-38.77|-1.82%|
|export_ms|2731.342|0|-2731.342|-100.0%|
|first_job_delay_s|3.0|4.0|1.0|33.33%|
|inspect_ms|14144.27|17990.14|3845.87|27.19%|
|integration_ms|202701.469|225965.259|23263.79|11.48%|
|native_first_ms|10495.61|12213.53|1717.92|16.37%|
|runtime_ms|115367.306|116331.088|963.782|0.84%|
|sync_ms|2983.464|1512.062|-1471.402|-49.32%|
|uv_seed_ms|1625.254|535.546|-1089.708|-67.05%|
|wall_s|343.0|345.0|2.0|0.58%|

wall_s 使用每次 startedAt 到 updatedAt，first_job_delay_s 为首个作业开始延迟。其余为毫秒，build_load 含双轮构建与加载，inspect 含内容检查，runtime 和 cleanup 有重叠。恢复与传输见 jobs 各步骤秒数，压缩独立时间、纯排队、实际账单均未知。一次组合对照不能识别各缓存的独立贡献，不能据此推断稳定提速或节省金额。保留主线与专用试验分支的窄范围策略，其他路径关闭，后续按负载再评估。

## 成本与回执

- native 缓存对象 12040114500，服务侧 68154149 字节。
- wheel 缓存对象 12040113427，服务侧 12968259 字节。
- sl45-v1-49070704713-1，ID 16658645136，7439 字节，到期 2026-12-16T05:20:39Z。
- sl45-v1-49070704713-2，ID 16658341878，7405 字节，到期 2026-12-16T05:27:50Z。

两份 ZIP 经独立 Runner 和 Mac 下载验收，文件集合、双摘要和业务映射核对通过。详见[回执](../experiments/phase-4.5/artifact-roundtrip.json)。服务可能淘汰缓存，不能按字节直接估算费用。

## 失败与恢复

[首轮失败](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49069349153) 在导出发现 Invalid cache blob。两个本机构建器均复现 cache.lock 和 ingest-locks，改为私有暂存后只移交三类 OCI 数据。补测篡改仍失败。初始本机历史 verify-compose 在检出变动期间退出 1，摘要未保留内部异常，固定修复版本完整重跑通过。未模拟真实服务中断。文件丢失、字节变动、重算摘要后改映射、混用尝试、错误归档摘要与新增文件均为离线副本反例。实际未命中完整运行通过。必要时通过修复 PR 关闭外部缓存，继续保留制品门。

## 平台与覆盖

Mac ARM64 实机和独立克隆共享 Desktop 引擎。工具版完整 Python 计划 16 项、快检 346、默认 928、增强 946（含 SDK 18）、证据专项 72，集合重叠。受管回归 16 项、历史回归 18 项。Linux 两轮各三镜像，第二轮用于三组网关和离线评测，操作与清理见[构建摘要](../experiments/phase-4.5/build-evidence.json)。全部为合成数据和 Mock 后端。Codex 辅助实现、记录与分析。Mermaid 仅静态核对，未做图形渲染验收。
