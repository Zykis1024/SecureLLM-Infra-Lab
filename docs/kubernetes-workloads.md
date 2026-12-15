# 双网关开发环境

本地 Apple Silicon，Docker Desktop，单节点 kind。延续[平台准备](kubernetes-local.md)的固定版本。`make kube-up` 返回后集群继续运行，客户端、Native 和 Hybrid 各一个副本。两个网关只通过 ClusterIP 提供服务。系统默认 kubeconfig 保持原样。

## 开始使用

在仓库根目录的干净检出运行。首次准备需要能下载依赖、固定的 kind 工具和节点镜像。已经启动的环境先用 `make kube-status kube-smoke` 查看。

```sh
make setup-all
make kube-prepare kube-doctor
make build-current
make kube-render test-workloads
make kube-up
make kube-status kube-smoke
```

|日常操作|入口与预期|
|---|---|
|查看实例|`make kube-status` 显示集群名、最后一次通过验证的配置、实际配置引用是否匹配和就绪副本数|
|检查服务|`make kube-smoke` 从 client Pod 经集群 DNS 和 ClusterIP 测试两个网关。检查实际进程的三项非敏感配置|
|切换配置|`make kube-tune` 将 Native 的每分钟限额从 60 调至 30，Hybrid 保持 60|
|恢复默认或更新镜像|`make kube-up` 使用 dev。代码变化后先提交并执行 `make build-current`。无变化时不替换应用 Pod|
|演练与回收|`make kube-rehearse` 在另一个集群执行创建、重复应用、调优、回退、Pod 替换和回收，不占用开发集群|
|结束开发|`make kube-down` 删除本工作区登记的开发集群、网络和私有状态。再次执行返回 absent。以后使用 `make kube-up` 创建新环境|

在已有集群查看 Kubernetes 资源时显式指定配置文件。以下命令只读。无需更改默认上下文。

```sh
kubectl --kubeconfig artifacts/phase-5.2/dev/kubeconfig -n sl-dev get deployments,services,pods
```

本机临时检查可在单独终端执行以下命令。按 Ctrl+C 停止，默认为本机回环。端口占用时可自行换用空闲端口。未启动长期转发。

```sh
kubectl --kubeconfig artifacts/phase-5.2/dev/kubeconfig -n sl-dev port-forward --address 127.0.0.1 service/gateway-native 18080:8000
```

随后访问 `http://127.0.0.1:18080/health`。Hybrid 的服务名是 `gateway-hybrid`，可换用 `18081:8000`。经过身份验证的合成对话已由 `make kube-smoke` 完成，无须在终端复制测试身份。

## 部署关系

```mermaid
flowchart TD
    B[base 共用模板] --> N[modes/native]
    B --> H[modes/hybrid]
    N --> D[overlays/dev]
    H --> D
    C[独立 client] --> D
    D --> T[overlays/tuned]
    D --> R[校验资源并绑定本地镜像]
    T --> R
    R --> A[Server-side dry run 与 apply]
    A --> K[sl-dev]
    K --> P[客户端 Pod]
    P --> S1[gateway-native]
    P --> S2[gateway-hybrid]
    S1 --> N1[Native Pod]
    S2 --> H1[Hybrid Pod 与 NeMo]
```

[共用模板](../deploy/kubernetes/base/)规定副本数、探针、挂载、用户、资源边界、滚动策略和服务端口。[模式层](../deploy/kubernetes/modes/)分别设置标签、选择器、镜像占位符、Secret 引用和运行模式。[开发层](../deploy/kubernetes/overlays/dev/)组合两个网关及独立客户端，所有对象在 sl-dev 内。[调优层](../deploy/kubernetes/overlays/tuned/)只改一个配置值。

`kubectl kustomize deploy/kubernetes/overlays/dev` 可查看原始渲染。输出有七个资源，含两份带哈希后缀的不可变 ConfigMap。运行器另外创建命名空间和两份按模式隔离的临时 Secret，使用已验收的本地镜像替换占位符。禁止把带占位符的渲染直接应用到其他集群。开发目录不包含真实业务身份。

|工作负载|CPU 申请 / 上限|内存申请 / 上限|启动检查预算|
|---|---|---|---|
|Native|100m / 1|128 MiB / 1 GiB|30 次，每 2 秒检查|
|Hybrid|100m / 1|512 MiB / 2 GiB|60 次，每 2 秒检查|
|client|10m / 250m|32 MiB / 128 MiB|只运行合成客户端|

网关副本数各为 1，滚动时允许增开一个副本。更改配置产生新 ConfigMap 引用，控制器替换对应的 Pod。老配置保留在当前集群用于恢复。单进程限流在替换后会重置，不提供跨副本配额。健康端点承担三个探针，客户端另验实际业务。资源值是开发配置，没有经过负载容量定标。

## 验收与恢复边界

- 资源写入前检查名称、选择器、镜像、探针和挂载，再由服务端预演。使用单独的字段管理器，遇到字段冲突停止，不强制接管。
- Native 与 Hybrid 都必须回复正常 Mock 对话。额外使用仓库已有的 NeMo 合成标记，Native 返回 200，Hybrid 返回带预期错误码的 403。该对照只验证模式接入，不能推断真实流量下的拦截率。
- 当源提交和镜像引用不变、目标配置档切换且实际更新或验证抛出异常时，重新校验所有权，尝试恢复上一份已验证配置并再次核验。原操作仍返回失败。服务端预演失败不执行切换。跨镜像版本更新、中断或主机故障没有相同的自动恢复保证。
- 健康请求允许短暂重试。两个对话各自最多发起六次 TCP 建连，每次连接超时三秒，失败间隔一秒。开始写入请求后不再重放，响应超时或语义不符即失败。观察记录中 `attempts` 是健康尝试次数，`connects` 按普通和标记对话记录建连次数。
- 进程重启后以 `make kube-status` 检查实际引用，再用 `make kube-smoke` 检查业务。状态命令显示的最后一次通过值不能替代实时健康判断。Docker Desktop 需要处于运行状态，本项目没有设置登录启动项。
- 项目独占当前工作区 `artifacts/phase-5.2/dev/`。该目录只允许当前用户访问，包含专用 kubeconfig、合成身份与所有权记录。不要提交、复制到文档或打包分发。镜像构建上下文不含该目录。清理前先停止转发并使用项目入口。手工删除目录会丢失归属记录。
- 如果节点、网络、配置文件指纹或命名空间身份不匹配，操作会停止。查看 kind 与本机引擎状态，确认归属，避免对其他上下文执行修复或批量清理。集群停机或 API 不可达时先让原环境恢复可查询状态。
- 验收演练采用独立集群。两个集群同时运行时需要更多可用资源。`kube-verify` 仍指向 Phase 5.1 的一次性单网关验证。
