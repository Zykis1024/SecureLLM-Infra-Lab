# 容器启动后，哪些约束真的生效了？

Dockerfile 选择解释器、依赖、代码和默认身份。构建得到的镜像可以重复使用。每次创建容器时，Engine 还需要决定挂载、网络、进程权限和资源。两个容器即使来自同一个 Image ID，也可能有完全不同的可写范围。这里把这些选择放进[运行策略](../config/docker/runtime.yaml)，把代码与依赖留在原镜像。

在 Mac 上，Desktop 的 Linux 虚拟机提供内核。Engine 接收创建请求，借助 containerd 和底层运行时启动进程。Namespace 划分进程、挂载和网络等可见范围，cgroup 负责资源统计和限制。它们与文件权限共同起作用，不能据此假定每个容器有独立内核。参见 [Docker 隔离机制](https://docs.docker.com/engine/security/) 和 [OCI Linux 配置](https://github.com/opencontainers/runtime-spec/blob/main/config-linux.md)。

## 从一条命令读懂验证边界

在三个 Phase 3.3 正式镜像仍保留的本机，运行 `./scripts/docker/runtime.sh compare native`。工具依次执行以下工作。

1. 对齐镜像标签、完整 ID、源码和历史构建输入。若本机只有同名的新镜像，应先核对来源，工具不会拉取替代品。
2. 为基线和加固分别新建容器。网关只向 Mac 回环发布临时端口。离线批处理没有服务端口。
3. 从 Engine 读取选定字段，在服务就绪后读取 PID 1 状态和挂载标记。进程身份、根目录只读、策略可读分别记录。短作业只做配置核对，批处理进程观测使用独立 Hybrid 作业。
4. 发送同一套合成请求，对齐响应和审计，再检查停机、重启与端口释放。最后按本次标签确认资源清理。

[权限](docker-least-privilege.md)、[写入](docker-readonly-filesystem.md)、[资源](docker-resource-management.md)和[配置](docker-runtime-configuration.md)各有独立证据。`test` 只运行加固组，`compare` 还检查同镜像两组行为。旧脚本继续保留历史行为。

本次仅限本机 Linux ARM64、单进程 Mock。没有验证多租户、集群策略、生产凭据托管或长期运行。回环端口约束入站发布范围，bridge 服务仍可能有外向连接。

## Phase 3.5 · Compose

[编排迁移](docker-compose-runtime.md)保留权限和资源限制，按工作负载另行核对网络、文件与卷。短任务仅保留有限的进程证据。
