# Phase 4.4 工具版验收报告

2026-12-13。基线 f3939e0，首版 936f0ac，修复版 3c008d4。[PR #19](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/19) 的[工具版 Actions](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49060486932) 实测 32c5f52，父提交分别为基线和修复版，树 1e10ad7。证据和文档提交后的 Head、最终合并及 push main 结果另见 PR。这里的通过结论仅适用于[归档对象](../experiments/phase-4.4/README.md)。

## 测量结果

|路径|实测|范围|
|---|---|---|
|Python Fast / 默认 / 增强|220 / 802 / 820 → 274 / 856 / 874|新增 54 项，增强含 18 项真实 SDK，专项与总数重叠|
|Linux AMD64|162.86 秒|Ubuntu 24.04，Engine 28.0.4，Compose 2.38.2，Buildx 0.39.1|
|Mac Desktop ARM64|98.97、100.91、89.23 秒|本地、独立克隆、故障恢复。Engine 29.10.1，Compose 5.8.1，Buildx 0.39.0|
|Mac 受管 current|16 项通过|含 10 项目、184 个 HTTP 对照位置、11 次服务发现、卷复现与清理|
|Mac 固定历史|独立复验|见[回归记录](../experiments/phase-4.4/regression.json)，不计入临时镜像运行数|

每个完整集成样本包括两轮各三个真实镜像、三种网关拓扑和独立卷项目。使用第二轮，实际 image_id 映射见各自 projects。每路径 92 个拓扑用例位置，回环和内网各 80 个审计组，DNS 共 5 次。双服务替换 Native 后核实同伴。Linux 的额度实验耗时 3780 ms，超过三秒窗口，不能据此单独证明重置原因。Mac 首次 2200 ms。离线四组各有独立 ID，六份模式结果各 60 条符合契约，标签匹配 Native 50、Hybrid 60，模型调用分别 55、50，NeMo 事件分别 0、100。

Linux 工作流从创建到更新时间约 239 秒，Docker 作业约 173 秒。集成内部双服务项目约 57.21 秒，是四个项目中最长的一个。六次构建合计约 30.42 秒，双轮缓存可共享。首轮与第二轮 native 构建约 12.87 秒和 0.17 秒，不能外推为固定收益。并行作业和嵌套计时不能直接累加。私库实际计费、长期 p95 和生产吞吐未知。

## 实际缺陷与恢复

1. [首轮 Linux](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49059721067) 的 compose-config 发生 KeyError，应用码 6，Make 返回 2。六个标签回收，最终 gate 拒绝。首次日志未记录具体键。修复渲染假值省略兼容性，保留源文件与真实挂载校验，增加失败位置与八项表示测试。相同 Linux 插件版本复验通过。
2. 首版受管 Compose 第三轮流量检查在 parity.py 状态断言失败。重建探针与流量首项共用默认合成身份。按用途隔离后复验通过，未放宽业务限流。新增一项针对该选择的测试。
3. 两次受控实机注入分别在 Native 就绪后停止服务、对临时期望副本替换摘要。协调器返回 6 和 4，均回收六标签及 Native 项目，未运行后续阶段。恢复后全流程通过。归属冲突、重复回收与缺失回执等使用离线测试，未在远端刻意制造失败。

## 边界及下一步

仅限合成数据、Mock 和本地加载。强制终止后需独立核查资源。构建结果未交付到 Registry。后续可评估按锁、平台和信任来源分区的缓存，以及有限留存的脱敏回执。先测冷暖样本与实际存储成本，再决定保留期限。回退须使生产与消费回执的改动一起撤销并重跑原质量门。

[运行说明](docker-container-integration-ci.md) · [契约](container-integration-contracts.md) · [架构决策](architecture.md) · [学习资料](learning-phase-4.4.md) · [面试](interview-container-ci.md)
