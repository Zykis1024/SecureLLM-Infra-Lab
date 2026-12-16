# Python Quality Gate 的验收契约

|必需层|操作和必要证据|拒绝条件|本地复验|
|---|---|---|---|
|fast|引导与默认环境、锁、依赖、五个源码根、脚本、平台、运维与 CI 测试|工具缺失、环境错配、Ruff、强制编译或测试非零|make setup 后 make ci-fast|
|default|独立默认环境，完整 tests|出现增强包、漏收集、非预期测试状态|make ci-default|
|enhanced|双环境、完整 tests 与 integration，校验数据、历史和当次观察|SDK 未执行、契约变化、历史复现失败|make setup-all 后 make ci-enhanced|
|gate|三个前置作业成功、三份有效回执与共同默认集合|结果缺失、出错、取消、跳过或身份不一致|make test-ci 执行真实汇总脚本的受控用例|
|合并前核验|最新 PR、目标基线、实际检出、当前完整 run 成功且满足评审|旧结果、仅局部成功、PR 基线变化、外部要求未满足|检查最近一次运行与 Git 记录|

自 Phase 8.1 起，按套件范围逐文件精确匹配 [清单](../scripts/ops/ci_inventory.json)。新增、删除和参数化变化都要在同一 PR 中审查清单差异。新增文件未登记、计数增减或登记值非正整数均拒绝放行。沿用收据字段 `deficient_files` 列出所有不匹配路径。可用 `.venv-nemo/bin/python -m pytest --collect-only -q tests integration` 检查收集结果。数量一致仍需审查测试内容，尤其要检查等量替换和断言变化。

所有远端路径均为 Full。Fast 只作第一层反馈。仅能力探测中的可选 Docker 状态允许不可用。没有可选的测试 job。必需步骤及输出未使用错误忽略。整个工作流若取消，外层检查必须拒绝，即使汇总尚未启动或未结束。

|输入|工作流及外层验收|
|---|---|
|三个 success，来源与集合一致，完整 run success|进入审核|
|failure、cancelled、skipped、未知、未创建、超时|不放行|
|回执为空、无效、角色或 SHA 错误、尝试不一致|不放行|
|旧头、其他运行或手动成功|不能替代最新 PR|
|分支保护未配置|执行者仍核对工作流与审批，不声称 GitHub 强制阻止所有人工合并|

```mermaid
stateDiagram-v2
 [*] --> Waiting
 Waiting --> Running
 Running --> Rejected: 缺项或失败
 Running --> Cancelled: 取消
 Running --> Review: 完整检查成功
 Review --> Waiting: 提交或基线改变
 Review --> Merge: 外部要求满足
 Rejected --> Waiting: 修复并重新运行
 Cancelled --> Waiting: 等最新版本
 Merge --> MainCheck
```

直接运行 `make ci-evaluation` 可单独检查三组评测。历史 reproduce 比较两批旧报告。新批次以临时目录运行两个模式，读取逐条有序观察并与 v1 比较。主机、时间和提交保存在单独来源字段中。单条观察改变就会失败。调用数来自 model_called，事件数来自逐阶段 SDK 状态。两者都不代表检测准确率。

```mermaid
flowchart LR
 V[校验数据] --> R[历史首轮与复验]
 R --> N[当次 Native]
 R --> H[当次 Hybrid]
 N --> D[逐条观察与 v1 比较]
 H --> D
 D --> E[合成样本聚合记录]
```

[本地受控故障](../experiments/phase-4.2/failure-propagation.json)验证非零返回和恢复。模拟取消或跳过使用真实 YAML 中的脚本和人工构造的 needs，不是一次远程事故。若需重跑，优先整次重跑，避免混合不同 attempt。

## Phase 4.3 下游条件

原 Python gate 的回执通过 workflow_call 导出，只有上游成功且身份一致时才能开始镜像构建。完整 CI 额外要求 Docker Build CI 和 CI Quality Gate 成功。单独的 Python Full 不能替代完整事件。见[镜像检查](docker-image-verification.md)。

## 4.4 最终判定

Python 回执保持原语义。下游 Docker 联合回执还必须绑定第二轮、五项映射与真实运行结果。详见[独立判定](container-integration-contracts.md)。

## 4.5 当前行为

最终门同时要求 Python、Docker 和独立验证成功，核对当前尝试和 Python 记录摘要。 见[作业图与复验](ci-artifacts-and-evidence.md)和[缓存策略](ci-cache-strategy.md)。
