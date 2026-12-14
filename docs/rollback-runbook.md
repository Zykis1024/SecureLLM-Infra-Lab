# 隔离回退手册

先执行 `make version-check rollback-plan delivery-preflight`。要求干净检出、Python 3.12、完整双环境、受支持引擎、至少 6 GiB 工作空间和可用基础镜像。计划只描述本轮 A 与 B 的预定关系，不搜索或接管正在使用的服务。只在允许启动本机临时服务时执行 `make rollback-rehearsal`，它与 delivery-rehearsal 共用完整路径。

```mermaid
sequenceDiagram
 participant S as 文件选择器
 participant R as 回环仓库
 participant C as 新建项目
 S->>R: 读取 A 三元组和配置
 S->>C: 运行 A 并核对两个版本及评测
 C-->>S: 提交 active A
 S->>C: 切换 B 并重验
 C-->>S: 提交 active B
 S->>R: 复读 previous A 摘要
 S->>C: 恢复 A 并实测
 C-->>S: 记录 rolled_back
```

```mermaid
flowchart TD
 A[上次有效 A] --> T[试运行 B]
 T --> F[真实探针按 A 版本判断 B]
 F --> E[保留失败码 6]
 E --> R[重新核对 A 和运行配置]
 R --> G[双网关和只读评测复验]
 G -->|通过| H[记为已恢复]
 G -->|未通过| X[记录 rollback_failed 并停止]
```

在 artifacts/phase-4.6/rehearsals 下按操作分目录，用同一项目锁及同文件系统原子替换写入 state.json。pending 表示正在试运行，active 表示最近验证结果，服务是串行创建并回收的临时项目，文件不表示持续有流量。每次检查实际容器 ID、两个 OpenAPI 版本、合成聊天、两组 60 条结果和只读导出。B 另跑三拓扑、审计和留卷复现。受控失败仅改变本轮探针预期。保留失败事件后才尝试一次恢复。恢复耗时从恢复开始用单调时钟测量，不含生产流量观测。

中断后核对操作号、实例标签、最后事件、active 和 pending。状态不一致、previous 不存在、旧对象不可取、配置或数据格式变化时停止。确认归属后才逐项回收本次容器、网络、卷和别名，禁止全局清理。受控重试只限同一有效许可，退出进程后须重新演练。目录保护与互斥仅覆盖同一检出，跨克隆由随机隔离命名区分。演练会停机，不回滚持久化用户数据，不执行不可逆迁移。若恢复也失败，保留诊断，禁止宣告健康或无限重试。
