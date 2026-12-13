# Docker 的三层平台边界

Mac 客户端经 desktop-linux 连接 Desktop 管理的 Linux ARM64 VM。后者提供内核、Engine 29.10.1 和构建器。容器里可以看到 Debian 12、Python 3.12.16 和 1 GiB cgroup 上限，和宿主机 24 GiB 内存的含义不同。独立样本在只读根、无网络、无源码挂载下执行，临时目录只接收提交中的探测模块。它没有原生主机的 Git 工作区或完整 Make 工具链。

[平台模块](../scripts/ops/platform_info.py)只读探测本地端点。[管理入口](../scripts/ops/environment.py)仍限制 Desktop 流程，保留现有脚本对 Context、架构、端口、目录和镜像来源的检查。Ubuntu 的本地 Engine 有响应只支持环境盘点。离线 Docker 测试同样不能代替真实构建。

|后续|先解决|验收要求|
|---|---|---|
|4.3 构建|识别本地 Linux Engine、Buildx 驱动和目标平台，校验上下文及磁盘|分目标验证 uv 与 Python 基础摘要、Wheel、应用层构建，记录镜像 ID|
|4.4 集成|将本机专有端口、卷与路径假设改成独立作业资源|运行网关、评测、健康检查及回收，模拟失败路径后检查残留|

[基础索引](../experiments/phase-4.1/multiarch-readiness.json)中两个 FROM 均有 amd64 与 arm64 子清单。Build Platform 指执行构建的系统，Target Platform 指制品运行目标。当前应用只验证 linux/arm64。后续在各目标验证完毕再考虑组合 OCI Image Index。未推送镜像。
