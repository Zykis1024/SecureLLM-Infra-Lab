# CI/CD 综合验收手册

从项目根目录运行，使用 Python 3.12。先看 [实测报告](phase-4.7-report.md) 确定待复核提交。要核对另一个提交，请在该提交的干净检出中操作，使用对应的代码与回执。

## 从代码到验收

```mermaid
flowchart TD
    S[检出事件对应的提交] --> F[快速检查]
    F --> D[默认环境]
    F --> H[增强环境与真实 NeMo]
    D --> P[Python 质量门]
    H --> P
    P --> B[三种镜像各构建两次]
    B --> I[第二轮镜像与 Compose 集成]
    I --> C[上传 CI 报告]
    C --> R[独立构建 A 与 B 并演练回退]
    R --> L[上传交付报告]
    C --> V[独立作业按 ID 下载并逐份验证]
    L --> V
    V --> J[比对当前源码和两份报告]
    J --> Q[最终质量门]
    Q --> M[复核 PR 与合并提交]
    M --> T[main push 重新验收]
```

四个 Python 作业、构建与集成、证据复核、最终质量门共七个实际作业。缓存命中不省略行为验证。各作业要求见 [上游准入清单](../scripts/ops/upstream.py) 和 [工作流](../.github/workflows/ci.yml)。CI 结果与仓库设置分开管理。质量门失败时停止合并，除非已有规则强制要求，否则它不能阻止拥有权限的用户手工合并。

## 三个复核层次

1. **历史证据**。运行 `make ci-history`。4.1 和 4.2 按文件名与原始字节摘要固定已审阅快照；4.3 至 4.6 逐个调用项目内的独立验证器。运行 `python3.12 -I -B experiments/phase-4.7/verify.py` 单独复核本次观测。历史成功不替代当前运行。
2. **本机重建**。进入新的干净克隆，在具备 Docker、Compose、Buildx、uv 和足够磁盘空间的开发机上，依次运行下列命令。第一步可能访问依赖源，容器构建需要基础镜像。独立克隆仍可能共享 Docker 引擎、镜像层和主机缓存。保留首次失败记录，按需检查剩余空间和本项目资源，禁止全局清理。
3. **托管复核**。从受信的 GitHub API 取得本仓库 CI 事件、提交、运行号、尝试号、七个作业和两份制品 ID。对 PR 同时核对基线、头提交和临时合并树。对 main 再看真实合并提交和 push 事件。确认所有必要步骤成功，再复核下载的原始 ZIP。

```sh
make setup-all
make ci-history test-acceptance
make ci-full
make ci-container-integration
make delivery-rehearsal
```

生成的报告在本机受忽略的 artifacts 路径中。`ci-container-integration` 需要干净提交并会建立临时资源。`delivery-rehearsal` 只在临时回环服务里演练，完成后检查清理结果。当前镜像和历史镜像的额外回归依赖已登记基线，在有相应记录的机器运行 `make build-current doctor-current doctor-historical verify-current verify-historical`。

## 双制品离线校验

按 [下载手册](ci-artifacts-and-evidence.md) 和 [交付流程](automated-delivery.md) 取得同一尝试的两个原始归档。不要解压再压缩。下面的四个摘要均为不含前缀的小写 64 位十六进制数。外部来源缺失时停止，不从待验归档自行生成预期值。

|环境变量|来源|
|---|---|
|`CI_ZIP`、`DELIVERY_ZIP`|CI、交付两个 ZIP 的直接文件路径，不经过符号链接|
|`MANIFEST`|独立验证日志 VERIFIED_RECORD 的 manifest|
|`ARCHIVE`|CI 制品 API digest 去掉 sha256 前缀，与 VERIFIED_RECORD.archive 逐字核对|
|`DELIVERY_SHA256`|DELIVERY_RECORD.digest，即 delivery.json 原始字节摘要|
|`DELIVERY_ARCHIVE`|交付制品 API digest 去前缀，与 DELIVERY_RECORD.archive 比较|

在进程环境中设好六个变量后执行 `make ci-acceptance`。检查输出 details 的 source、manifest、delivery、archive、delivery_archive 与本次运行的 ACCEPTANCE_RECORD 相同，逐一比较三个目标指纹。离线命令接受外部指定的历史运行，不联网推断最新提交，不提供签名或授权。托管模式额外核对当前事件与 Git 树，最终质量门验证运行号、尝试号、检出 SHA 及两项内容摘要。

## 如何解释差异

- CI 第二轮与 B 组都指向当前项目版本。在同一运行内比对构建平台、SDK、Docker Server、Compose、Buildx、运行配置以及每个目标的锁文件、输入、依赖清单和应用文件摘要。A 组是独立的演练版本，按原交付规则校验。
- 复建可能改变层字节、配置、时间和镜像 ID。每个归档仍需通过原有内部一致性校验。联合比对也不能证明逐字节相同、跨平台软件包完全一致或外部镜像来源可信。
- 证据不全、失效、作业中断、跳过或轮次混合都不放行。先保留失败步骤和运行链接，再对同一提交完整重跑。不要跨尝试拼装回执。仅缓存失效时按已有策略完整重建。
- 两份制品申请的留存期见 [缓存与证据说明](ci-artifacts-and-evidence.md)，实际以 API 过期时间为准。过期后使用已归档观测做历史分析。需要新鲜证明时，重新执行流水线。

## 向 Phase 5 交接

三种角色、运行时配置、健康检查、非特权约束、评测退出状态、卷与回退演练作为下一阶段的输入。部署前仍需决定实验集群、镜像导入方式和适配的资源边界。此次未向 GHCR 或 Docker Hub 发布镜像，未创建集群，未验证集群滚动升级或生产可用性。
