# Kubernetes 综合验收与复现手册

Phase 5.4 至 5.7 共用一个入口。一次正式验收创建一个专属 kind 集群，在同一组服务上依次执行资源准入、Helm 生命周期、内部路由、策略、CPU 扩缩容和滚动恢复，最后核对卸载与资源回收。Docker Desktop 保持运行，常驻开发环境继续沿用[双网关手册](kubernetes-workloads.md)。

## 运行

在 Apple Silicon Mac、Docker Desktop、Python 3.12、uv、kubectl、GitHub CLI、curl、openssl 环境中，使用干净检出。首次运行需要访问官方依赖源。实测主机给 Docker 分配约 7.75 GiB 内存和 10 CPU，另有一个开发集群运行。运行期间不要变更 Git 检出或执行其他集群管理任务。

```sh
make setup-all
make kube-prepare kube-doctor
make kube-platform-prepare
make test-kube-platform
make kube-platform-verify
```

已准备的环境只需最后一条。准备命令使用本地缓存，不安装全局软件。复核仓库内首轮记录可用 `.venv/bin/python -B -m scripts.ops.platform_record`。离线复核不启动 Docker。远端 CI 跑离线契约，实际集群演练单独在本地进行。

|依赖|来源与约束|
|---|---|
|[kind 环境](kubernetes-local.md)|单个 ARM64 节点，独立 Docker 网络和回环 API，工作区私有 kubeconfig|
|[Helm](https://github.com/helm/helm/releases/tag/v4.3.3)|v4.3.3，检查发行包和二进制的 SHA-256，仅提取指定文件|
|[Metrics Server](https://github.com/kubernetes-sigs/metrics-server/releases/tag/v0.9.1)|v0.9.1，官方清单固定摘要，导入平台镜像后再核对节点配置摘要|
|[Traefik](https://github.com/traefik/traefik/releases/tag/v3.8.2)|v3.8.2，使用 ARM64 摘要，仅创建 ClusterIP|
|[依赖锁定与部署代码](../scripts/ops/cluster_addons.py)|限定工作区工具路径，两段 TLS 连接分别校验服务端身份，不复用用户的集群上下文|

## 集群内路径

```mermaid
flowchart LR
    V[visitor] --> R[sl-router ClusterIP]
    C[client] --> R
    R --> I[Ingress 主机名规则]
    I --> N[Native Service]
    I --> H[Hybrid Service]
    C --> N
    C --> H
    N --> P[Native 1 至 3 副本]
    H --> Q[Hybrid 1 副本]
    K[kubelet] --> M[Metrics Server]
    M --> API[资源指标 API]
    API --> A[HPA]
    A --> P
```

### 5.4 资源管理

[资源策略](../deploy/kubernetes/autoscaling/budget.yaml)限定 sl-dev 的 Pod 数、CPU 和内存申请量及上限。服务端 dry-run 检查默认值、单容器超限与累计配额超限，三次均不会运行额外业务 Pod。Native 每副本 CPU 申请为 100m，内存申请为 128 MiB。扩容期间由 [HPA](../deploy/helm/securellm/templates/hpa.yaml) 拥有副本数，模板不再写固定 replicas。

目标利用率 30% 对应每副本 30m CPU，缩容稳定窗口 30 秒，缩容策略每 15 秒最多减少一个副本。该组参数只用于演示控制环。生产参数需要另做业务压测。控制器算法背景见 [Kubernetes HPA 文档](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)。

采样分为空闲、负载和停压后三段。缺失的初期 CPU 指标保留为未知，只有连续两次低于目标、单副本就绪、端点与指标数量匹配才确认空闲或恢复。集群内 client 串行访问 Native 的 /health 约 100 秒，每秒目标上限 210 次，最多 21000 次。合成流量仅用于触发控制器。记录实际请求数、错误、每 Pod CPU 与内存、期望及就绪副本、端点和 SuccessfulRescale 事件。没有手动修改 HPA 目标副本数。

### 5.5 内部路由与隔离

[Traefik](../deploy/kubernetes/network/router.yaml) 只监听本实验命名空间的 Ingress，使用命名空间内只读角色。它需要读取本实验服务、路由、EndpointSlice 和 Secret 元数据与内容，不应在此命名空间混放真实业务凭据。使用独立类注解 sl-local。客户端向 sl-router.sl-dev.svc.cluster.local:8080 发送请求，Host 分别为 native.sl.test 和 hybrid.sl.test，无需修改宿主机 DNS。

[路由与网络策略](../deploy/helm/securellm/templates/routing.yaml)将两种主机名按模式分流。未知 Host 返回 404。普通聊天两侧应成功，合成标记仅在 Hybrid 得到预期 403。NetworkPolicy 限定直达网关的来源。visitor 可以通过路由健康检查，不能直连两个业务服务。此验证只覆盖该命名空间与入口路径。两个主机名均不对外公开。

### 5.6 应用封装

[Helm Chart](../deploy/helm/securellm/) 管理两个 ConfigMap、Deployment、Service、NetworkPolicy、Ingress 与可选 HPA。每个命名空间仅使用一个发行实例。身份摘要由运行器提前创建并独立管理，不把测试身份写入 values、命令行或报告。运行器先 lint、打包，再用本轮镜像引用安装包。默认镜像为不可拉取的占位符。

|Helm 修订|动作|证据|
|---|---|---|
|1|安装开发配置|普通请求及模式对照|
|2|应用 values-tuned.yaml|仅 Native 替换，限额 60 → 30|
|3|回滚至 1|原配置恢复，Hybrid 身份保持|
|4|应用 values-scale.yaml|CPU 指标、扩缩容事件与真实端点|
|5|再次回滚至 1|HPA 移除、双网关业务复验|

### 5.7 联合验收

关闭 HPA 后，在同一集群再次运行[双副本滚动更新和故障恢复](kubernetes-reliability.md)，防止两个控制器同时改变副本数。主动执行 Helm 卸载并检查资源残留。删除临时集群、网络和本轮镜像标签，保留固定镜像、工具与构建缓存。终端回执指向 `artifacts/phase-5.7/<运行编号>.json`。快照复算检查源码、准入、版本、策略、路由、扩缩容、更新、回退、恢复和清理。实验中间文件不会进入 Git。

## 失败时如何处理

- 缺少固定依赖时重新运行准备命令。摘要不一致时检查来源，禁止跳过校验。
- HPA 短暂 unknown 属于可能出现的指标预热状态。若超过时限，检查资源 API 是否就绪和 Pod 是否具有 CPU 申请值。
- 负载期间未得到匹配端点、扩容与缩容事件时验收失败。先检查资源与采样时序，不将空指标记为 0。
- 临时集群与日常开发集群分开管理。不要用 `make kube-down` 清理本阶段，它面向常驻开发环境。异常断电可能遗留资源，应根据本轮归属记录核对后再处理，禁止批量删除。
- 运行目录中的临时 kubeconfig 和合成身份仅用于本机，不要发布整个 artifacts 目录。
