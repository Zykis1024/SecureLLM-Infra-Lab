# Phase 4 准入评估

## 4.1 复核

以下早期分层已在 [兼容性验证](phase-4.1-report.md) 中部分落地。最新工作流覆盖范围以[基线表](ci-engineering-baseline.md)为准。下一阶段见 [Python 质量门](python-ci-readiness.md)。

目前可以开始设计自动化检查。发布、签名、凭据与部署仍需独立评审。现有 [CI](../.github/workflows/ci.yml) 在 Ubuntu 24.04 上准备 Python 3.12 与 uv 0.13.1，检查默认依赖、部分目录的 Ruff 与编译、默认 pytest。它未覆盖本阶段本机 Docker 流程。下表为建议分层。

|检查|可复用入口|前置条件与缺口|失败处置|
|---|---|---|---|
|PR 快速反馈|setup-all、verify-fast|需要双环境、锁文件缓存和网络预算，扩展到 scripts 与 evaluation|保留失败步骤与版本|
|业务回归|verify-python|增强环境、NeMo、数据集和历史报告|将语义差异与环境变化分开|
|构建|build-current、doctor-current|干净检出，原生 Linux runner 的 context 和平台尚未适配|丢弃未经核对的待发布批次|
|容器|verify-current|本机预检假设、动态端口、卷权限、可用内存与超时需重测|回收当前作业资源并单列回收失败|
|独立对照|verify-final|网络、磁盘与运行时预算，考虑受控计划任务|按层展示差异，禁止隐藏失败|
|历史样本|verify-historical|需特定镜像原件，通用 runner 没有这些镜像|保留缺项，不以临时镜像替代|
|交付|尚未实现|需要仓库权限、制品策略、审批与回退方案|先做私有候选产物验证|

缓存键至少区分系统、架构、解释器、uv、锁文件和目标，避免不同信任来源共写缓存。不要跨作业复用本机发布记录或虚拟环境。证据白名单包括摘要、脱敏测试计数、物料清单和受控构建记录，按提交与运行 ID 归档并设置保留期限。拒绝上传环境、认证配置、原始访问日志与整个 artifacts。PR 仅需读权限，未来发布应独立授权。在明确 Linux Engine 兼容性和实际执行时间之前，不把桌面配置直接当作通用 CI 前提。

本阶段保留原工作流，未发布镜像或新增远程执行器。

## 平台与执行入口

当前触发为 main 推送、PR 和手动 dispatch，权限为 contents read。建议先在 GitHub 托管 Ubuntu 上对照 make check、make test、make test-enhanced，验证 Make 与 Bash 路径、锁和临时目录，再组合 verify-fast 和 verify-python。Linux AMD64 需确认各 wheel 与构建平台，Linux ARM64 需重新核验本地引擎标识与存储。独立 Builder 的输出未必在测试 Engine 可见，需验证传递后身份。未来自托管 Runner 要隔离工作目录、引擎和权限。现阶段在 macOS Desktop 使用 build-current、verify-current，在适配完成前保留两类结果的区别。
