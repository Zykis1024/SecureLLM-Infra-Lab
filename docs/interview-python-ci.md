# Python CI 面试复盘

个人 AI 辅助开发实验。以下长版提纲在前一段基础上展开，演示可用 [PR #17](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/17) 与[实际证据](../experiments/phase-4.2/README.md)。

## 30 秒

我把两份有重叠的工作流整合成同一张依赖图。快速检查后并行验证两个 Python 环境，再核对实际检出和用例身份。修复后的 Ubuntu 作业通过 734 项默认和 752 项增强测试，包含 18 项真实 NeMo 测试。

## 1 分钟

补充为什么保留两个解释器。可选依赖可能掩盖默认网关的缺包，默认 job 会检查隔离，增强 job 额外对照两组各 60 条合成观察。用一次真实 PR 解释各阶段的复现命令。

## 3 分钟

画出依赖图。解释上游被跳过时为什么需要显式检查 result，为什么比较 nodeid 摘要和 run attempt。演示真实工作流汇总脚本的离线测试。展示人工取消与实际远程成功样本的区别。说明平台保护与流水线结论分别核验。

## 5 分钟

再展开编译缓存案例、空集合的 5 → 6 → 2、历史与当次评测差异以及作业总秒数和墙钟区别。说明尚未验证的 Linux 镜像、账单与生产负载；最后展示来源记录如何服务下一阶段。

## STAR 与追问

|Situation|Task|Action|Result|
|---|---|---|---|
|原 CI 重复默认测试|保留覆盖|将默认、增强和快速检查显式分层|三份身份回执和一个可审查结论|
|同秒改写后编译漏报|稳定复现|固定长度与时间戳，对照强制编译|旧命令 0，修复后 1；增加回归用例|
|需要识别空集合|验证失败传播|在隔离克隆临时清空专项后恢复|底层 5，Make 2，恢复通过|

- 追问为何没有承诺提速。不同 Runner、事件和覆盖范围使单次数据无法代表长期效果。
- 追问摘要的局限。摘要可比较身份，不能证明同名测试内部行为未改变。
- 追问为何未发布。当前验证边界是 Python 与合成评测，镜像及交付另行验证。

## 中英文简历素材

始终保留“个人 AI 辅助实验 / AI-assisted personal lab”说明。

|方向|中文|English|
|---|---|---|
|AI Infra|在 Ubuntu 重跑双模式合成评测并与基准逐条对照|Compared paired synthetic evaluations against versioned observations on Ubuntu.|
|DevOps|设计四作业工作流和缺项拒绝逻辑|Built a four-job CI workflow that rejects missing results.|
|Python 后端|验证默认和增强环境的用例身份一致性|Verified shared pytest collection identities across Python environments.|
|平台工程|统一 Make 计划、本地证据和远程摘要|Connected Make plans with local evidence and job summaries.|
|AI 安全|使用真实 NeMo 组件验证确定性规则的运行记录|Validated deterministic gateway observations with the real NeMo SDK.|
