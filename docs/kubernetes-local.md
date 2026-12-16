# 在 Apple Silicon 上验证本地 Kubernetes

这套实验把项目已有的 Native 网关交给单节点 kind 集群运行。独立客户端从集群内访问网关。结束后删除本次集群，保留工具、节点镜像缓存和脱敏的验收记录。它不会创建常驻服务。

## 从干净检出复现

在根目录操作。准备项目要求的 Python 3.12、uv、运行中的本机 Docker Desktop 和原生 kubectl。项目预检要求 Docker 至少分配 2 个 CPU 和 4 GiB 内存。这是本实验的资源预算。首次下载需要访问 GitHub、Docker Hub 与依赖源。

```sh
make setup-all
make test-kube
make kube-prepare
make kube-doctor
make build-current
make kube-verify
```

|命令|观察内容|
|---|---|
|`test-kube`|不接触集群，检查拓扑、版本、模板、导入身份、就绪重试与失败清理|
|`kube-prepare`|仅在本项目的 artifacts/phase-5.1 目录准备并校验 kind，再获取带摘要的节点镜像|
|`kube-doctor`|检查本机 Docker 上下文、引擎、资源、kind、kubectl 和节点平台，没有集群写操作|
|`build-current`|以当前干净提交重建并更新项目管理的三个 current 标签，历史标签保留|
|`kube-verify`|只导入 Native，完成整个实验。重复调用会使用不同集群名和临时配置|

本轮使用 [kind v0.33.0 的发布文件](https://github.com/kubernetes-sigs/kind/releases/tag/v0.33.0)。固定节点镜像见 [cluster.yaml](../deploy/kind/cluster.yaml)。本工具只接受 v1.36.4 服务器与相邻一个次版本以内的客户端，现场仍需核对实际 kubelet 与服务器版本。参考 [Kubernetes 版本偏差规则](https://kubernetes.io/releases/version-skew-policy/#kubectl) 和 [kind 使用说明](https://kind.sigs.k8s.io/docs/user/quick-start/)。本轮没有验证 Linux 主机上的 kind，也没有更改 Docker Desktop 内置 Kubernetes。

## 请求经过哪些组件

```mermaid
flowchart TB
    M[Mac 与项目内 kind] --> D[Docker Desktop Linux ARM64]
    D --> N[单节点 kind 与 containerd]
    K[临时 kubeconfig] --> A[仅回环的 API Server]
    A --> N
    I[当前 Native 镜像] --> V[按配置摘要核对导入]
    V --> N
    N --> C[独立客户端 Pod]
    C --> DNS[CoreDNS]
    C --> S[ClusterIP Service]
    S --> G[Ready 的网关 Pod]
    R[Deployment 与 ReplicaSet] --> G
    P[ConfigMap 与临时 Secret] --> G
```

[网关模板](../deploy/kind/gateway.yaml) 需要由 [运行器](../scripts/ops/kind_lab.py) 补入已登记的镜像名和临时合成数据。不要直接应用到其他集群。客户端与网关不共享业务环境变量，真实用户数据不进入实验。API 使用本机回环的随机端口，服务类型为 ClusterIP，不开宿主机业务端口。kind 节点需要在本地 Docker 中运行，网关容器本身以 UID/GID 65532、只读根文件系统及独立临时卷运行。

网关申请 100m CPU 和 128 MiB 内存，限制为 1 CPU 和 1 GiB。滚动策略允许额外一个 Pod，资源预算需容纳两个网关及客户端和系统组件。startup、readiness、liveness 暂用同一个 /health。它只能说明服务可处理健康请求，业务可用性由客户端额外发起带临时身份的 Mock 对话验证。该实验没有验证多副本全局限流、外部访问、持久化数据或跨节点调度。

## 判断一次运行是否有效

1. 看控制面 readyz、节点 Ready、容器运行时、CoreDNS 与镜像配置摘要。Docker Desktop 顶层 ID 可能指向 OCI 索引。导出对应平台镜像，核对层并比较配置摘要与 CRI 返回的配置 ID。
2. 确认初始、删除网关 Pod 后重建、修改模板注解滚动更新、回滚到第一版四个阶段各有新的 Pod UID。每次都要看到匹配 UID 的就绪 EndpointSlice，集群 DNS 结果与 Service 地址一致，健康与模拟对话内容正确。
3. 查看 `artifacts/phase-5.1/sl51-*.json` 的 status、cleaned、checks、health_attempts、elapsed_ms 和 commit。每个阶段耗时包含控制器等待及客户端复核，不能当作不可用时长。单次删除 Pod 允许中断，未测连续流量下的可用性。
4. 运行 `python3.12 -I -B experiments/phase-5.1/verify.py` 可离线检查已提交观测。真实集群与 GitHub CI 分开记录，托管流水线执行离线契约和原有容器测试。

## 失败处理

- `make kube-prepare` 先检查项目目录中的 kind。有文件但 SHA-256 与 [固定摘要](../scripts/ops/kind_lab.py) 不符时停止，保留原文件供检查。确认来源并移开损坏文件后再重试。
- 首次下载仅使用 GitHub 官方发行页。curl 有连接超时、总时限和重试限制。遇到支持的传输错误（含 curl 35）会使用 GitHub CLI 从同一发行版另取同一文件。备用路径需要可用的 `gh`，禁用交互提示。两条路径都在临时目录校验后才安装。写盘失败或摘要不符时不会改走备用路径。
- 报错中 `kind release fallback` 指备用下载失败，先检查 GitHub CLI 和网络。`node pull` 指后续节点镜像获取失败，检查 Docker Desktop 与镜像源后重跑同一命令，保留固定镜像摘要。
- 当前镜像指向其他提交时先确认工作树干净，再执行 `make build-current`。容器配置摘要不同应停止实验，分别核对本地镜像与导入结果。
- DNS 或网络刚切换时，客户端只对建立连接和健康请求做有限等待。错误的地址、异常健康内容与业务结果均会导致失败。不会自动重发对话。`exec -i` 仅说明运行客户端时出现错误，不能仅凭这一项确定根因。
- 失败后检查本次回执与清理状态。若进程被强制结束，可能来不及生成回执。结合启动时间核对以 sl51- 开头的专用节点和网络，确认归属后仅处理本次对象。禁止清空全局 Docker 资源或切换其他集群的默认上下文。
- 版本升级需同步审查固定的工具 SHA-256、官方节点摘要、客户端兼容范围、离线用例及实测记录。实验性独立 Docker 网络参数也需要随 kind 升级复查。
