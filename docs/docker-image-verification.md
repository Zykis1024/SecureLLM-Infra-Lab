# 镜像身份、内容与重建判据

## 来源

```mermaid
flowchart LR
 C[Git commit] --> B[检出干净且输入受限]
 B --> H[按路径排序并汇总字节摘要]
 H --> S[git show 暂存]
 H --> E[evaluation 来源 JSON]
 S --> X[核实实际上下文]
 E --> X
 X --> I[Buildx load]
 I --> V[核对 OCI 与文件清单]
```

[Build](../scripts/docker/images.py) 冻结提交时间、源文件和锁。每个文件用 SHA-256，路径映射按键排序并紧凑 JSON 编码后再哈希。默认拒绝额外文件。evaluation 单独纳入数据、工具和动态来源，来源文件不参与自身输入哈希。native 和 hybrid 输入相同，variant 与运行配置不同。基础镜像从 [Dockerfile](../Dockerfile) 的索引 digest 查出目标平台唯一子项，这是固定索引的解析证据，未签名，未取得独立构建证明。

```mermaid
flowchart TD
 U[uv-tool] --> B[builder]
 P[python-base] --> B
 P --> R[runtime]
 R --> G[gateway]
 G --> N[native]
 G --> H[hybrid]
 R --> E[evaluation]
 B --> NB[native-builder]
 B --> HB[hybrid-builder]
 B --> EB[evaluation-builder]
 NB --> N
 HB --> H
 EB --> E
```

## 逐项核实

|范围|检查|
|---|---|
|共同|本地 ID 与临时 tag、OS/架构、固定 source、完整 revision、variant、inputs、非空层与正字节数、/app、65532:65532|
|native|基础依赖、无 NeMo、模式 native、uvicorn 单 worker、关闭访问日志、8000/tcp、健康检测定义|
|hybrid|同一网关参数、模式 hybrid、实际导入 NeMo 0.25.0|
|evaluation|python -m evaluation 和 --help、无网关配置、NeMo 与 httpx、评测数据、锁及 /opt/securellm/build-source.json|
|探针|按 ID、只读、禁网、无宿主挂载、禁提权、丢弃 capabilities、限制 CPU/内存/PID、临时 /tmp，退出按 CID 和临时标签复核|

包比对覆盖已安装分发名称与版本、关键包存在与开发工具排除。uv pip check 检查构建依赖关系。文件摘要覆盖 /app 项目内容和 /opt/securellm，虚拟环境通过包清单独立验证。该检查没有逐字节扫描基础文件系统、每个 wheel 或全部下层内容。探针验证解释器和导入，不启动后台网关。

```mermaid
flowchart LR
 A[创建独有 tag] --> B[构建与加载]
 B --> D[定向检查]
 D --> P[离线探针]
 P --> C[归属确认并回收]
 B -->|错误| C
 D -->|错误| C
 C --> R[记录结果]
 R -->|两轮成功| V[逐目标比较]
```

两轮复用同一 builder，各自创建新上下文和 tag。依赖摘要编码规范化 Python 包版本映射、排序后的 dpkg-query 输出和 Python 版本。文件摘要基于核验成功的相对路径及内容哈希。自 Phase 8.1 起使用严格比较，核对来源、平台、依赖、文件、层 DiffID 序列和镜像 ID，另外要求目标、锁、输入与选定配置一致。与旧 release.snapshot 的清单编码范围有差异，禁止直接跨工具比较摘要。

层 DiffID 表示解压后的层。Image ID 为引擎返回的本地标识。配置检查摘要只覆盖选定字段，不能当作 OCI 配置 blob digest。索引、平台 manifest、层、配置与本地 ID 分开解释。本轮未推送，自有镜像无已验证的 Registry 发布摘要。任一硬条件失败即阻断。同次复建中的 ID 或层差异会阻断，历史数据仍按原实验契约解释。

## 容器消费者

独立构建入口仍在逐镜像检查后回收引用。CI 的联合入口另将第二轮保留至最后一个项目结束，用实际 Image 字段反查目标。[运行时契约](container-integration-contracts.md)说明联合回执。
