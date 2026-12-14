# Docker 容器集成 CI

## 从干净检出复验

在项目根目录使用 Python 3.12、uv、Make、可访问依赖源的本机 Docker 与 Compose 插件。Mac 用 Desktop ARM64，Ubuntu 用本机 AMD64 default。不要在有本地源码改动或自定义远程引擎的目录运行实机命令。宿主增强解释器执行独立参考请求，需要安装锁定的 NeMo Guardrails 0.25.0。无需真实身份、模型或 GPU。

```bash
make setup-all
make test-container-ci
make ci-container-preflight
make ci-container-integration
.venv/bin/python -I -B experiments/phase-4.4/verify.py
```

离线测试执行真实 gate 脚本并替换 Docker 调用。预检核实环境和插件能力。完整命令会构建、加载本机镜像，创建短期容器、回环端口、网络和卷，结束时按归属回收。读取已归档实验只需 Python 3.12 标准库。构建可能访问依赖源并复用引擎缓存。不会发布镜像。

## 作业关系

[总工作流](../.github/workflows/ci.yml) 处理 pull_request、push main、workflow_dispatch。按事件与引用划分并发组，仅 PR 会取消被取代的运行。独立调试 [Python 工作流](../.github/workflows/platform-compatibility.yml) 不会验证运行镜像。4.4 的六项职责如下。4.5 在 Docker 与最终门之间增加独立下载作业，当前七作业流程见[报告说明](ci-artifacts-and-evidence.md)。

```mermaid
flowchart TD
 F[fast] --> D[default]
 F --> H[enhanced]
 F --> P[Python Quality Gate]
 D --> P
 H --> P
 P --> B[Docker Build CI]
 P --> Q[CI Quality Gate]
 B --> Q
```

原先 B 的 ci-docker-repro 完成两轮即释放，现在 B 准备 setup-all 后运行 ci-container-integration。Docker 作业上限 40 分钟，Ubuntu 24.04，contents 只读，检出不保留凭据。Q 无仓库权限、无检出、上限 3 分钟。失败诊断可在成功时跳过。新阶段没有修改分支保护。

## 镜像交接

```mermaid
flowchart LR
 A[本次检出] --> B[第一轮三目标]
 B --> C[留存元数据并回收引用]
 C --> D[第二轮三目标]
 D --> E[逐目标比较及保留引用]
 E --> F[配置与实际 Image 核对]
 F --> G[四组专属项目回收]
 G --> H[释放第二轮标签]
 H --> I[复核检出与发布回执]
```

[构建器](../scripts/ops/image_ci.py) 继续用 Buildx 向本地 daemon 加载。双轮比较输入、内容、依赖与配置，允许记录导出 ID 差异。独立构建入口不延长标签寿命。集成的 [协调器](../scripts/ops/container_ci.py) 用 ExitStack 在同一作业内持有第二轮对象。目录外临时覆盖文件只写 image，Compose 不重建或拉取。受管 current、历史基准和本次临时标签相互独立。

```mermaid
flowchart TD
 N[native] --> A[gateway-native]
 H[hybrid] --> B[gateway-hybrid]
 E[evaluation] --> C[integration-client]
 E --> W[evaluation]
 E --> R[evaluation-reader]
 C --> A
 C --> B
 W --> V[结果卷]
 V --> R
```

五个服务按需执行。三个项目分别测试 Native、Hybrid 和双服务，第四个项目离线验证卷。内部客户端及读写端均为短任务，不能按常驻服务计数。每个项目使用独立随机标识，与 Compose 项目标签和自有标签交叉核对。归属不清时拒绝接管。

## 提交与结果传递

```mermaid
flowchart LR
 A[Base] --> M[PR 测试合并 SHA]
 H[Head] --> M
 M --> T[核对 tree]
 T --> V[审查最终 PR]
 V --> R[正式双父合并]
 R --> P[push main 新 SHA 全量重跑]
```

```mermaid
flowchart TD
 A[三个 Python 角色] --> P[Python 汇总回执]
 P --> B[核对身份后构建]
 B --> C[镜像与服务观测]
 C --> D[清理后导出 Docker 联合回执]
 P --> Q[独立判定]
 D --> Q
```

PR 事件的 headSha 与实际 GITHUB_SHA 分开记录。树相同不代表提交身份相同。构建和运行共用一个 docker 角色输出，校验详见[契约](container-integration-contracts.md)。手动重跑应选择全套作业，避免不同 attempt。PR 是否允许合并还取决于审批、分支状态和适用规则。

## 失败定位

先看首个失败步骤和 step、location，再对照 projects、rows 的回收标志。默认诊断只提供异常类别和有限源码位置。正常时核对 Job Summary 中的轮次、目标前缀、健康与审计数量和持久性。应用层 3 代表环境不可用，常规契约拒绝可见 4，运行异常可见 6，子进程超时可见 124。Make 可能统一返回 2。回收分支出错不可当成已通过。

外部强制终止或宿主失联可能截断收尾。在当前引擎按原项目双标签和 ID 只读核查，有争议时保留现场。禁止全局 prune。修复后从干净检出完整重跑。若需撤回，经单独评审的 revert PR 一并撤销新入口、覆盖和 gate 变化，保留历史实验及原 Python 和双轮镜像检查。

[工具实验](phase-4.4-report.md) · [问答](learning-phase-4.4.md) · [面试材料](interview-container-ci.md)

## 4.5 行为

Docker 作业完成容器与构建器回收后传输受控报告，独立作业不启动服务。 见[作业图与复验](ci-artifacts-and-evidence.md)和[缓存策略](ci-cache-strategy.md)。

## 4.6 交付扩展

保留原 CI 的两轮构建。另在回环仓库消费后的 B 上重跑原容器契约，再对 A、B、A、故障 B、恢复 A 五次选择逐次验证。额外检查不并入原 92 个位置的计数。见[回退手册](rollback-runbook.md)。
