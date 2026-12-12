# Mac 上的 Docker 实验环境

Phase 3.1 验证目标是把主机、虚拟机、容器和应用依赖分别测清楚。当前网关仍按[本机说明](../README.md)运行。Docker 负责构建、分发、运行应用环境，便于比较相同依赖在不同主机上的行为。AI 服务还需分别验证硬件后端、模型文件和资源预算。

## 从安装到第一条命令

1. 先核实 `sw_vers`、`uname -m`、`sysctl -n kern.hv_support` 和 `df -h .`。Docker 的 [Mac 安装页](https://docs.docker.com/desktop/setup/install/mac-install/)列出滚动系统支持范围及至少 4 GB 内存要求。安装前重新核对当时要求。
2. 从官方 Apple Silicon 渠道取得安装包，核对[官方发布校验值](https://docs.docker.com/desktop/release-notes/)、签名和公证。已有安装先检查，避免覆盖。首次引导由使用者审阅许可。只用高位回环端口，无需为本实验配置低端口特权。详见[权限说明](https://docs.docker.com/desktop/setup/install/mac-permission-requirements/)。
3. Desktop 管理 macOS 上的 Linux 虚拟机与工具。CLI 通过所选 Context 访问 Engine 的 API。Engine 中的 daemon 负责镜像、容器、网络和卷的管理，底层 runtime 启动隔离的进程。Docker 可用性以客户端和服务端都返回有效信息为准。
4. 运行 `./scripts/docker/check-environment.sh` 后再执行 `./scripts/docker/smoke-test.sh`。脚本可直接找到应用内 CLI。若终端尚未识别 docker，可仅在当前会话将 `/Applications/Docker.app/Contents/Resources/bin` 加入 PATH。

## 组件与边界

|对象|职责|如何观察|
|---|---|---|
|OCI|定义镜像、分发与运行时等互操作规范|检查镜像 manifest 和平台|
|Registry / Image|仓库存放镜像，镜像由配置及文件层组成|`docker image inspect alpine:3.22`，摘要见[镜像清单](../experiments/phase-3.1/image-inventory.json)|
|Container|从镜像创建的运行实例，有独立可写层|`docker ps -a`，按本轮标签过滤|
|Compose|通过 YAML 描述服务和依赖|`docker compose version`，本轮验证 config|
|Buildx / BuildKit|前者选择构建器并发起构建，后者处理构建图及缓存|`docker buildx inspect` 和最小构建。参阅[构建器文档](https://docs.docker.com/build/builders/)|
|Network / Port|同一用户定义网络内按别名通信，发布端口供主机访问|[端口发布](https://docs.docker.com/engine/network/port-publishing/)仅绑定 127.0.0.1|
|Volume / Bind Mount|引擎管理的数据空间和主机指定路径|跨容器核对[卷](https://docs.docker.com/engine/storage/volumes/)内摘要，并验证只读挂载|
|CPU / Memory|控制进程组可用的 CPU 时间与内存上限|[资源约束](https://docs.docker.com/engine/containers/resource_constraints/)与 cgroup v2 双重核对|

## 本机结果和排错

2026-12-12 实测 Desktop 4.102.0、CLI 与 Engine 29.10.1、Compose 5.8.1、Buildx 0.39.0、BuildKit 0.35.1。两次 [14 项检查](../experiments/phase-3.1/)均通过。Linux 未运行正式应用或 NeMo，未执行 AMD64。资料查询日期同上。

|现象|处理顺序|
|---|---|
|CLI 找不到|先看应用内 CLI 和用户工具目录，再检查当前终端 PATH|
|只有 Client|确认 Desktop 完成引导、引擎就绪、Context 是本机|
|环境检查 BLOCKED|确认覆盖变量用途、Socket 归属、Builder 驱动。不要自动切换远程环境|
|拉取失败|核对官方镜像标签、网络和剩余空间。保留错误类别，避免覆盖本地已有镜像|
|端口不通|核对容器运行状态、动态端口及容器监听地址，保持主机回环限制|
|清理失败|保留运行 ID，按[资源复核流程](docker-validation.md)排查|

[Apple Silicon](docker-apple-silicon.md) · [本次报告](phase-3.1-report.md) · [学习问答](learning-phase-3.1.md)
