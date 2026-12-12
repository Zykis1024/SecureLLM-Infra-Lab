# Docker 验收矩阵

工具提交 97c3071。下表是实验归档时的结果，远程集成当时尚未完成。每行表示一个验收类别。命令、运行模式和限制见[机器可读矩阵](../experiments/phase-3.7/acceptance-matrix.json)。

|编号|阶段|对象|要求|观察|结论|边界|
|---|---|---|---|---|---|---|
|A01|3.1|[Environment](../experiments/phase-3.7/environment.json)|确认环境|双环境通过|PASS|同一 Mac|
|B01|3.6|[Python Development](../experiments/phase-3.7/regression-summary.json)|两套测试|默认与增强 649/667|PASS|用例重叠|
|C01|3.2|[Dockerfile](../experiments/phase-3.7/image-build-results.json)|可构建三目标|三目标构建成功|PASS|仅 ARM64|
|D01|3.3|[Image Build](../experiments/phase-3.7/image-build-results.json)|区分首次和复用|BUILT 后 REUSED|PASS|共享缓存|
|E01|3.7|[Image Provenance](../experiments/phase-3.7/image-provenance.json)|确认检出身份|三目标绑定 97c3071|PASS|本地校验|
|F01|3.4|[Dependency Inventory](../experiments/phase-3.7/dependency-comparison.json)|清单绑定镜像|三份物料清单|PASS|未签名|
|G01|3.2|[Container Runtime](../experiments/phase-3.7/runtime-validation.json)|实际运行检查|三目标执行|PASS|单机|
|H01|3.4|[Runtime Hardening](../experiments/phase-3.7/runtime-validation.json)|核对运行策略|实测字段符合策略|PASS|非安全认证|
|I01|3.5|[Docker Compose](../experiments/phase-3.7/compose-validation.json)|五角色正确编排|10 个项目|PASS|按需运行|
|J01|3.5|[Networking](../experiments/phase-3.7/network-validation.json)|服务名解析|11 条解析观测|PASS|项目网络|
|K01|3.5|[Storage](../experiments/phase-3.7/storage-validation.json)|保留与回收|Reader 复核成功|PASS|临时卷|
|L01|3.5|[Service Lifecycle](../experiments/phase-3.7/lifecycle-validation.json)|服务恢复|启停重启和重建成功|PASS|小样本|
|M01|3.2|[Business Behavior](../experiments/phase-3.7/compose-validation.json)|对照 HTTP|184/184|PASS|合成数据|
|N01|3.4|[Security Gateway Compatibility](../experiments/phase-3.7/behavior-parity.json)|双模式行为|每轮 22 和 24 项匹配|PASS|Mock|
|O01|3.5|[Evaluation](../experiments/phase-3.7/evaluation-validation.json)|复现历史|各 60/60 历史匹配|PASS|标签正确率另计|
|P01|3.6|[Operations Automation](../experiments/phase-3.7/operations-validation.json)|入口可解析|75 个均 dry-run|PASS|未逐条独立实跑|
|Q01|3.7|[Fresh Clone](../experiments/phase-3.7/fresh-clone-validation.json)|无本地项目状态|16 步通过|PASS|共享引擎|
|R01|3.7|[Reproducibility](../experiments/phase-3.7/build-reproducibility.json)|比对来源、依赖、文件与行为|四项一致|PASS|不要求位级一致|
|S01|3.7|[Resource Cleanup](../experiments/phase-3.7/cleanup-validation.json)|自动项目回收|每组 10 个均回收|PASS|保留历史与缓存|
|T01|3.7|[Documentation](../experiments/phase-3.7/../../docs/docker-engineering-overview.md)|文档覆盖|技术资料和问答已编写|PASS|Mermaid 仅查结构|
|U01|3.7|[GitHub Integration](../experiments/phase-3.7/../../docs/phase-3.7-report.md)|合并与主线检查|实验归档时尚未合并|PARTIAL|以 GitHub PR 与最终回执为准|
|V01|3.7|[Phase 4 Readiness](../experiments/phase-3.7/../../docs/ci-cd-readiness.md)|识别执行器差距|已区分本机和 Ubuntu|PASS|未实施交付|

[PR #15](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/15) · U01 在归档切面为 PARTIAL。完整检查与合并状态请查看关联 PR。
