# 隔离镜像交付

工作流沿用两份 YAML 和七个作业。Python 质量门之后构建原有三目标两轮，第二轮跑集成并回收。保留 4.5 的八文件报告。随后同一 Docker 作业独立构建两组三目标，每组使用新标签并重新检查。原 CI 报告不能还原已清理的镜像。

```mermaid
flowchart TD
 PR[同仓或外部 PR] --> R[只读 CI]
 M[push main] --> R
 D[手动运行] --> R
 R --> L[回环 Registry 演练]
 L --> U[报告制品]
 M --> Q[仅主线可核对候选资格]
 Q --> X[GHCR 写入关闭]
```

```mermaid
flowchart LR
 P[Python 质量门] --> C[原有构建和容器检查]
 C --> A[八文件报告]
 A --> B[独立构建与演练]
 B --> E[单文件交付报告]
 E --> V[另一 Runner 验两个制品]
 V --> G[CI 最终门]
 G --> S[核对最新 main 和来源]
 S --> H[等待真实授权]
```

## 追踪一个对象

```mermaid
flowchart TD
 S[commit 与 tree] --> I[staging 输入及锁]
 I --> D[本地 ID 与运行探针]
 D --> T[save 导出 config 和 diff IDs]
 T --> F[固定 gzip 层及 manifest]
 F --> A[冻结本轮许可]
 A --> R[回环逐包传输]
 R --> G[按摘要 GET 清单及全部内容]
 G --> L[加载新别名并复核 config]
 L --> C[Compose 实际 Image 与业务验证]
```

引擎可能以 config 或另一层对象表示 ID。config 关联解压后层的 diff ID，清单引用压缩 blob 的字节摘要。记录每层大小并在离线核验时重构本次单平台 OCI manifest。索引选择要求架构唯一，未发布多架构索引。native 和 hybrid 使用相同源码文件列表、不同目标与依赖，evaluation 包含数据集与 CLI。integration-client 和 evaluation-reader 使用 evaluation。

临时服务固定 Distribution 镜像摘要，仅绑定宿主 127.0.0.1 动态端口。Docker Desktop 虚拟机的 localhost 与宿主不同。宿主端客户端不接收任意 registry 地址，不使用个人登录。按 repo/manifests/摘要 读回，逐层完整下载，校验后以新别名导入共享引擎。新标签只是 Compose 选择器，每次创建前核 ID，服务启动后再检查实际映射。共享底层存储，不声称使用独立物理引擎。独立 Runner 下载的是报告。

```mermaid
sequenceDiagram
 participant P as 许可控制器
 participant R as 临时仓库
 participant C as 消费者
 P->>R: 写入 native
 P->>P: 保存部分进度并模拟丢失响应
 P->>R: 重读同一 manifest
 R-->>P: 一致则复用 冲突则停止
 P->>R: 写入 hybrid 和 evaluation
 C->>R: 逐一按摘要获取
 C->>C: 验证完整集后才可选择
```

本轮只在进程内持有许可，磁盘进度可核对同一次部分传输。进程丢失后不得读取旧 JSON 自行恢复审批。回环仓库关闭后清单只能用于审计。真实交付需要另外解决持久对象、可信审批与可用通道。见[审批](release-approval.md)、[恢复](rollback-runbook.md)与[实测](phase-4.6-report.md)。

## 技术依据与限制

使用 [OCI Distribution](https://github.com/opencontainers/distribution-spec/blob/main/spec.md) 的 blob 和 manifest 接口，按 [Docker save](https://docs.docker.com/reference/cli/docker/image/save/) 与 [Docker load](https://docs.docker.com/reference/cli/docker/image/load/) 在引擎和宿主间传输。这里只处理本项目导出的单平台镜像，不提供通用归档导入。事件与留存核验参照 [Actions 运行 API](https://docs.github.com/en/rest/actions/workflow-runs)和[制品 API](https://docs.github.com/en/rest/actions/artifacts)。
