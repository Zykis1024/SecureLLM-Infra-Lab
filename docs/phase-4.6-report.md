# Phase 4.6 · 版本与隔离交付验收

[PR #21](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/21) 的工具提交为 729ed27321671174b96c9ae7a232fac4c7eeac53，测试合并为 0aae3567b6553edea3dcf04ca9ad0d3111f2e4ec，树为 a4605bd6e298b2067ca65faff4e1d66b8e33ea91。本页只归档工具头。[最终检查](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/21/checks)与正式合并后的 push 运行另行核对。

## 实验设计与测量

D01–D03 核对 21 个原始 heads、0.1.0 未发布、三处投影、Mac 独立克隆及默认与增强环境。预览 0.1.1rc1 不落盘。Mac 克隆复用宿主引擎和项目 uv 缓存，额外以无解析索引的安装缓存复测。D04–D08 在 Mac 与[托管 Linux](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49260817376)各取一次工具提交的成功观测。在原双轮三目标集成之外独立构建 A 0.1.0rc1 与 B 0.1.0，检查同一许可下首包续作、冲突阻断、全量读取与计划和受控故障恢复。模拟版本只在隔离构建中出现。

|环境|演练秒数|B 压缩层逻辑字节|计划恢复全程 ms|故障恢复健康 ms|恢复业务 ms|恢复全程 ms|
|---|---:|---:|---:|---:|---:|---:|
|Mac ARM64|181.31|277233003|7005|3267|3278|6673|
|Actions AMD64|396.35|317613880|23826|17595|17641|23400|

从恢复项目开始计时，业务时间覆盖网关探针，全程包括评测及回收。故障探针返回 6，恢复后返回 0。没有持续流量采样，无法报告停机时长。逻辑大小重复计算共用层，不能据此推算账单。使用真正的 NeMo SDK 和 Mock 模型。原集成保留三条路径各 92 个位置、两条容器路径各 80 组审计、四组评测六份结果各 60 条。

默认 1014，增强 1032，快检 432，交付 86，NeMo 18。这些集合重叠。详情见[回归记录](../experiments/phase-4.6/regression.json)、[Mac 观测](../experiments/phase-4.6/mac.json)、[Linux 观测](../experiments/phase-4.6/linux.json)及[逐步结果](../experiments/phase-4.6/run.json)。

## 失败与验证

- 宿主与 Desktop 虚拟机的回环不同，改用宿主 OCI 传输。第一次拒绝了两种网关共用输入的合法结果，修复后区分输入、目标与镜像配置。uv 离线预览改用 frozen 和锁检查，避免依赖解析索引。[首次运行](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49258412052)和[第二次运行](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49259169190)在更新 PR 时取消，均不放行。
- [Linux 冷启动失败](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49259551448)中容器身份检查拒绝，旧路径将进度与 ID 混读。改用独立 cidfile，并以合并输出夹具回归。失败日志未记录完整启动流，归因依据是代码、复现和修复后实测。
- 本机独立克隆的原容器集成曾在 buildx 查询基础镜像清单时退出。保留首次失败记录，对同一检出重跑完整集成。
- D09 按 ID 独立下载，4.5 和交付 ZIP 分别为 7286、4914 字节，详见[制品](../experiments/phase-4.6/artifacts.json)。按 PR 三天申请保留。16 项离线反例全部拒绝，涵盖副本缺项、重算摘要后错配及 ZIP 截断。另在独立克隆变更必需步骤名，测试失败，恢复原字节后通过。受管镜像 16 项和历史镜像 18 项验收通过。D10、D11 与 D13 以最终 PR、main 和本地回执为准。
- D12 受阻。无可信远端审批通道，包状态不可核实且未获得真实包写入许可。未创建标签、Release 或生产部署，无独立双人审核。演练是一次性回环操作，记录不能使已回收的对象继续可取。

参见[版本](version-management.md)、[流程](automated-delivery.md)、[审批](release-approval.md)、[回退](rollback-runbook.md)和[离线验证](../experiments/phase-4.6/README.md)。
