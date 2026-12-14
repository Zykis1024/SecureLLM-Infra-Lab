# CI 依赖缓存的范围与取舍

[流水线](../.github/workflows/ci.yml) 的 Docker 作业是唯一读写者。Python 三个作业仍按原计划安装和验证。策略位于 [cache_ci.py](../scripts/ops/cache_ci.py)。本地 `make ci-cache-plan` 计算两个候选键，普通环境 zone=off，计算不会联网或写入远端。

|来源|读写域|条件与原因|
|---|---|---|
|本仓 push main|main|精确恢复，缺失时通过打包与上传后才保存|
|本仓 ci/cache-artifacts-evidence → main|trial-PR号|实验用 merge ref，独立于 main，规则同上|
|其他 PR、fork、手动、缺少身份|off|不进行这两类恢复或保存，原流程完整执行|

仓库 ID 与名字必须一致。缓存前缀不能提供保密性，按分支可能读到基础分支缓存的前提选公开依赖。GitHub 侧并发组由事件和 ref 区分。新 PR 提交可取消同组旧任务。并发写同键时回查实际缓存 ID，不能以步骤绿灯推断成功。保存发生在独立下载之前，下载失败时不能把已保存缓存当作放行凭据。

```mermaid
flowchart LR
 A[事件与仓库] --> B{授权域}
 B -->|off| C[无外部缓存]
 B -->|main 或 trial| D{精确恢复}
 D -->|匹配| E[验证后消费]
 D -->|空目录未命中| F[受控取回与构建]
 D -->|残缺或异常| X[失败并诊断]
 F --> G[构建和上传后尝试保存]
```

## 安装消费者

```mermaid
flowchart LR
 L[uv.lock] --> W[两项 Linux wheel]
 A[Actions Cache] --> W
 W --> V[文件集合 长度 SHA256]
 V --> U[uv pip 离线安装]
 U --> D[默认环境]
 U --> N[NeMo 环境]
 D --> S[make setup-all]
 N --> S
 S --> T[复查版本]
```

只允许公开来源的 pydantic-core 和 ruff，单件小于 32 MiB，合计上限 64 MiB。冷路径由 pip 下载锁定 URL，完整核对后才交给 uv。热路径在两个空环境中以 --no-index、--offline、--no-cache、--no-deps 和唯一 --find-links 安装。其余依赖仍需正常同步。项目 .uv-cache、虚拟环境和下载元数据不上传。两个键的 v1 共同输入含 OS、机器架构、Python 补丁版本、uv 版本、锁和项目声明。wheel 另含包选择和环境组合。依赖键不含普通文档，更新这类文件仍触发整个 CI。

## 构建消费者

```mermaid
flowchart TD
 A[GitHub 精确键] --> B[本地 OCI 目录]
 B --> C[独立 BuildKit 层缓存]
 C --> D[第一轮 native 依赖步骤]
 D -->|需要执行| E[构建器内 uv mount]
 C --> F[同一作业第二轮]
 G[四个清单输入] --> H[native-builder 导出]
 H --> I[只取 OCI 数据]
 I --> A
```

层键另含 Dockerfile、.dockerignore、目标、平台、安装选择与固定 BuildKit 镜像。Linux x86_64 GitHub 托管环境保留默认引擎检查，创建具名 docker-container builder，确认端点和架构，按名销毁并回读。Mac 和关闭域保留原驱动。不把宿主环境变量整体传给工具。

显式 local 导入和 mode=min 导出由 Actions Cache 传输，未使用 gha 后端。冷路径在集成之后用四个文件构成的上下文导出 native-builder。隔离 cache.lock 和 ingest-locks，仅允许 oci-layout、index.json、blobs，校验 blob 文件名与内容，限制 256 MiB。无应用运行层、模型、原始报告和挂载目录。内部文件一致性不等于独立来源签名。命中要查看首轮 native 指令编号、导入和 CACHED 记录，同机第二轮只证明本次复用。详细对照见[实验](phase-4.5-report.md)。

## 预算与恢复

两个目录每一组上限合计 320 MiB，实际服务存储另计，历史键可能累积。只用精确键，不设宽泛回退。空返回或 false 走无可用命中路径，平台原因未知时保留未知。服务故障若表现为无命中且目录干净，则完整重建。硬错误、动作超时、残留内容、来源错误或清理异常按失败处理。不要清共享缓存。必要时单独 PR 把 scope 改为 off 并更新策略测试，保留下载验证。变更格式时提升键版本。参考 [GitHub 缓存作用域](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching)、[Docker local](https://docs.docker.com/build/cache/backends/local/)、[uv CI](https://docs.astral.sh/uv/guides/integration/github/)。

## 4.6 交付缓存边界

原缓存只用于受限依赖。候选复用同一引擎的构建层，独立生成并验证三份镜像。uv 冻结预览不依赖缓存里的解析索引。OCI 内容、审批事实与选择状态不得进入 Actions Cache。
