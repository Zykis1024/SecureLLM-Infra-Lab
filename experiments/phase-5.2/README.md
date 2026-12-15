# 双网关实测快照

在项目根目录执行 `python3.12 -I -B experiments/phase-5.2/verify.py`。脚本仅使用标准库。先检查 [JSON 快照](observations.json) 的 SHA-256，再比较源码版本、服务身份、Pod 替换范围、配置、业务响应和回收状态。摘要与快照由同一仓库保存，未提供外部签名。

|部分|产生方法|
|---|---|
|rehearsal|`make kube-rehearse` 的一次完整实机回执，含两份导入摘要和五次观测|
|fault|已验证 dev 后，用进程内临时测试包装器调用原始 smoke，收集真实 tuned 结果后抛出一次 Failure。检查原操作失败，补偿部署执行真实 smoke，解除包装后再次独立 smoke|
|dev|演练前后在原开发集群检查两种模式，最后两次调用 kube-down 核对 removed 和 absent|

[操作手册](../../docs/kubernetes-workloads.md)说明前置环境。复测时使用自己的独立开发环境，先构建当前提交，执行 `make kube-up`、单独再次执行 `make kube-up`，运行 `make kube-tune` 后另行执行 `make kube-up`。在 `make kube-rehearse` 前后各执行 `make kube-smoke`。结束实验时对自己的环境依次执行两次 `make kube-down`。该操作会删除当前工作区开发集群。若要保留环境，只运行临时演练即可。

`make test-workloads` 包含无集群的配置恢复边界测试。受控失败包装器只用于本次实验。对应真实验收步骤见 [报告](../../docs/phase-5.2-report.md)。复验新源码时使用新的提交与 tree，不能用旧快照作为准入结果。
