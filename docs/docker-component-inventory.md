# 从实际镜像生成组件清单

执行 `./scripts/docker/runtime.sh inventory all`。工具核对历史 Image ID、源码和构建输入，复用镜像检查取得的虚拟环境 [Python 分发包元数据](https://docs.python.org/3/library/importlib.metadata.html)。在禁网、只读的加固实例内用 dpkg-query 读取状态为 installed 的包名、架构和版本。使用本机镜像，无需上传镜像。参见[实现](../scripts/docker/inventory.py)。

|目标|Python 包|Debian 包|含解释器和应用的组件数|举例|
|---|---:|---:|---:|---|
|[Native](../experiments/phase-3.4/sbom/native.json)|15|105|122|无 NeMo|
|[Hybrid](../experiments/phase-3.4/sbom/hybrid.json)|67|105|174|额外声明 NeMo Guardrails 0.25.0|
|[Evaluation](../experiments/phase-3.4/sbom/evaluation.json)|67|105|174|评测组直接声明 HTTPX 0.29.0，增强环境已有该包|

共同直接依赖为 FastAPI 0.165.2、Pydantic 2.14.4、PyYAML 6.0.4、Uvicorn 0.56.0。传递依赖包括 Starlette 1.10.0、AnyIO 4.16.0 和 pydantic_core 2.50.5。增强组还包括 NumPy 2.5.5。[对照清单](../experiments/phase-3.4/component-inventory/comparison.json)显示，相比 Native 增加 52 个 Python 包，共同版本无变化，系统包一致。镜像均为 Debian 12、CPython 3.12.16。项目锁文件描述可选安装集合，不能代替安装结果。

## 文件如何复核

[SPDX](https://spdx.github.io/spdx-spec/v2.3/) 和 [CycloneDX](https://cyclonedx.org/docs/1.6/json/) 都能表达软件物料清单。这里使用自有 securellm-inventory 1.0.0 导出 CycloneDX 1.6 JSON。metadata.component 以镜像引用及完整 ID 标识容器，应用版本用构建源提交。组件为平面列表，组名区分解释器、应用、Python 与 Debian 架构。三份均用[官方 schema](https://github.com/CycloneDX/specification/tree/1.6/schema)离线验证通过。

重新生成时用 Image ID 与按组、名称、版本排序的组件进行比较。生成时间和 UUID 有意不同。核对存档字节时使用 `shasum -a 256 experiments/phase-3.4/sbom/*.json`，对应比较表各目标的 cyclonedx.json 项。

清单未覆盖包管理器之外的所有文件、内嵌库、完整依赖图、许可审计、签名或外部服务。没有生成 SPDX 清单。格式合规与覆盖范围须分别报告。
