# 独立复建能证明什么

以工具提交 `97c3071` 为实验对象。在本机根目录构建一次，新检出再构建一次，随后在根目录运行两次 `make verify-final`。最后两次都使用专用临时标签并向 Buildx 传递 `--no-cache`。这会重新运行安装步骤，uv 缓存挂载、引擎、上游来源和宿主仍可能复用。第二次 `make build-current` 返回 REUSED 表示检查完已有镜像，并未发起一次独立构建。

|层次|核对方法|本机结论|
|---|---|---|
|提交与输入|[逐文件清单](../experiments/phase-3.7/source-inventory.json)和提交中的原始字节|同一树和目标摘要|
|环境|[引擎和平台](../experiments/phase-3.7/environment.json)|相同 Linux ARM64，未更换 Builder|
|依赖|[包集合与解释器](../experiments/phase-3.7/dependency-comparison.json)|三目标与各自基准相同|
|文件|[运行探针](../experiments/phase-3.7/filesystem-comparison.json)|受控应用、配置与评测文件一致，未比较完整根文件系统|
|镜像身份|[各轮层列表及 ID](../experiments/phase-3.7/build-reproducibility.json)|观察到不同层和 ID，不能宣称位级一致|
|业务|[宿主对照](../experiments/phase-3.7/behavior-parity.json)、[评测](../experiments/phase-3.7/evaluation-validation.json)|所测契约与历史结果一致|

## 如何解释差异

先定位首个不同层，再区分安装阶段输出、文件时间与打包元数据。当前实验能定位到层和必要文件摘要，尚未逐个解包归因。一次早期复建下载 Pillow 发生连接超时，保留原锁及参数重试成功。即使已有缓存，也不能假设新机器能离线完成首次构建。

`make verify-reproducibility` 可单独执行复建。运行后先看步骤状态，再逐项看 matches。来源、平台、依赖、必要文件或行为不符会失败。从 Phase 8.1 起还会强制核对层 DiffID 序列和镜像 ID，任一差异都会失败。上表保留历史结论。当前所选镜像的实际 ID 仍须严格符合本地发布记录。

[实验目录](../experiments/phase-3.7/) · [工作流](docker-workflows.md)
