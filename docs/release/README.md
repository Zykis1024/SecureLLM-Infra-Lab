# v0.1.0 源码发行 · Initial Public Release

[GitHub Release](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/tag/v0.1.0) · [发行说明](../../RELEASE_NOTES.md) · [许可](../../LICENSE) · [第三方](../../THIRD_PARTY.md) · [隐私](privacy.md) · [维护手册](maintainers.md)

原仓库已公开。首次发行以主线验收通过的提交为准，附注标签为 `v0.1.0`。发行页记录提交、源码树、CI 运行和附件校验值。

## 下载与验收

[ZIP](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/download/v0.1.0/SecureLLM-Infra-Lab-v0.1.0.zip) · [tar.gz](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/download/v0.1.0/SecureLLM-Infra-Lab-v0.1.0.tar.gz) · [SHA256SUMS](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/download/v0.1.0/SHA256SUMS)

1. 选择具名附件，按[发行说明](../../RELEASE_NOTES.md)核对 SHA-256。GitHub 自动生成的归档不属于本清单。
2. 两个附件均从标签指向的提交导出，包含源码、文档、合成样例、测试、部署定义及入库的实验材料。验证时逐个比对文件路径和 Git 内容标识。
3. 解压后可运行本机 Mock 演示。检查 Git 历史的任务请克隆仓库并检出该标签。
4. 本版只分发项目源码及随附资料，第三方材料保留各自条款。依赖需另行安装。未发布容器镜像、模型权重或托管 API。

## 私库候选验收（历史记录）

[本地验收摘要](../../experiments/phase-11/readiness.json)绑定实现提交及源码树。在全新克隆中复制 uv 下载缓存，重建两个独立环境，运行下列版本计划、回退计划、完整 Python 检查和离线演示。默认与增强套件存在重叠，专项测试计入相应集合。摘要仅说明该次实测，后续提交以 [PR 检查](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/33/checks)为准。未进行公开切换、外部推理、真实发行或新一轮集群压测。

## 最终提交复验顺序

1. 从固定提交干净检出，执行 `make setup-all`、`make version-check`、`make release-plan` 和 `make rollback-plan`。比对项目版本、虚拟根和 FastAPI 版本。计划只供审阅。
2. 执行 `make ci-full test-nemo ci-history` 和 `.venv/bin/python -B -m docs.demo.report`。对照双语说明、测试清单和演示输出。
3. 确认 PR 与合并后主线的最新工作流均通过，下载同一运行尝试的 CI 与交付证据。比对源码树、三目标、校验清单和预期故障后的恢复。见[联合验收](../ci-cd-acceptance.md)。
4. 在已准备的兼容主机上单独验证[镜像复建](../docker-build-reproducibility.md)、[集群](../kubernetes-platform.md)、[监控](../observability.md)和[模拟模型](../deepseek.md)。真实模型不参与例行复验。
5. 若结果不符，停止发布并保留失败记录。仅对已拥有的临时资源执行[回退演练](../rollback-runbook.md)。已对外发布时按受影响对象单独制定撤回、通知和修订版计划，不移动已发布标签。

## 发行决策记录模板

|字段|待审批时填写|
|---|---|
|提交 / 源码树 / 标签|完整 SHA、完整树 SHA、拟议标签|
|范围|源码、文档、数据、制品、镜像分别列明|
|审阅|权利人、许可证、第三方附件、隐私审查、维护联系人|
|证据|CI 运行号与尝试、平台收据、文件和镜像摘要|
|批准|批准人、日期、授权范围、已知风险、失效条件与撤回责任人|

实际 GitHub 权限和[交付策略](../release-approval.md)另行核对。表格和回环演练均不构成发布授权。
