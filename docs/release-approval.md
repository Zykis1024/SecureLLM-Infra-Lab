# 交付资格与批准

当前权限仅覆盖代码、CI 和一次性回环仓库。没有启用可写包的工作流。仓库检查未发现现成受保护 Environment，包列表查询缺少 read:packages，无法证明目标包的存在性、可见性或关联。不能据私库状态推断包也私有。仓库合并、分支保留设置及真实发布分别授权。

```mermaid
stateDiagram-v2
 [*] --> Frozen
 Frozen --> Blocked: 远端通道不可核实
 Frozen --> Approved: 本轮回环实例许可
 Approved --> Rejected: 内容变化或撤回
 Approved --> Expired: 时间窗结束
 Approved --> Partial: 首包核实
 Partial --> Partial: 重读同摘要
 Partial --> Published: 三目标已传输
 Published --> Verified: 按摘要复核
 Verified --> Rehearsal: 允许隔离演练
```

本地策略在内存中绑定仓库 ID 1493451478、源、平台、实例、槽位、版本、三目标摘要、配置、证据、操作 ID 和 1800 秒时间窗。仅演练，不代表所有者批准或独立双人审核。原始任务的授权不写入制品。已验证许可不能重放。远端适配只生成受限计划，返回 BLOCKED。候选包名仅限 ghcr.io/zykis1024/securellm-infra-lab- 加 native、hybrid、evaluation。

## 启用前的工作

1. 以可信 API 分页核对指定 push main 的 CI 路径、项目与来源 ID、最新 SHA 和 tree、最新完整尝试、七个作业与关键步骤。upstream.admit 用于检查读取的快照，要求 24 小时内完成。必须在调用前单独验明最新状态、下载来源和两个制品的有效性。函数本身没有发布能力。
2. 先确认三包可见性及关联、已有引用、写入身份、存储上限与保留策略。若已有同名不同摘要、证据过期、审批服务不可用或要求独立审核者但无人可审，立即停止。
3. 使用可信主线重新准备并实跑候选，冻结确切三元组，提供可持续复读的不可变来源，核对批准主体、意图、版本、位置、期限、运行 ID、前一有效集和部分失败处理。另行取得用户明确授权。所有者一次确认与独立审查必须分别描述。
4. 将来若开放真实写入，须独立评审专用最小权限作业、不可取消的交付域互斥、逐包条件写入和受信回执。排队后重新核对批准与实际目标，读不到明确结果时先查再决策。未验证集合禁止激活。不得自动删包、创建环境、开启公开或降级审核。

## 平台依据

参考 [GitHub 环境保护](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)区分能力与实际配置。参考 [GHCR](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)和[包权限管理](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility)检查命名、权限和关联。当前仅有只读预检结果，不能推断未来账户套餐或审核能力。

## 原库可见性切换

[只读证据核验](../scripts/ops/upstream.py)默认期望 `visibility="private"`。确认同一仓库已公开后，维护者才能在读取该次运行的可信上下文中显式传入 `visibility="public"`。两边的仓库名、数字 ID 和布尔状态须一致。API 若同时返回 visibility 字段也必须匹配。不可由待核验的 PR 选择期望值。

两种情形都只接受原库 main 上新鲜、成功、来源一致的 push 证据，均返回 `publication="BLOCKED"`。Fork PR 可以参与原库测试，但不具备发布资格。私有包预案、真实发布权限、Git 标签和仓库可见性分别管理。相关回归见 [test_upstream](../tests/test_delivery.py)。
