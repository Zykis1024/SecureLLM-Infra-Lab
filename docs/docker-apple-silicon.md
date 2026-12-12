# Apple Silicon 与 Linux 运行边界

平台由操作系统与 CPU 指令集共同决定。M5 主机运行 `darwin/arm64`，通过硬件虚拟化承载 `linux/arm64`。Apple 提供[在虚拟机运行 Linux 的框架](https://developer.apple.com/documentation/virtualization/running-linux-in-a-virtual-machine)。Desktop 支持[多种 VMM](https://docs.docker.com/desktop/features/vmm/)，本次未采集具体实现。

|层次|实测或含义|
|---|---|
|Host OS|macOS 27.2.1，Apple M5，arm64，本次主机进程未转换|
|Guest OS|Linux VM 提供 Linux 7.0.14-linuxkit 内核。Engine 识别为 linux/arm64|
|Container|容器进程共享虚拟机的 Linux 内核，使用各自用户空间。Alpine 与 CPython 均报告 aarch64|
|ISA|ARM64 与 AArch64 常用于表示 64 位 Arm 平台。AMD64 和 x86_64 指另一类 64 位指令集|

虚拟化提供来宾计算环境，同架构代码可使用原生指令。跨指令集执行可能需要模拟或翻译。本次选择明确的 linux/arm64 镜像，主机、引擎、镜像和进程架构相符。Buildx 宣告支持 linux/amd64，未运行该平台。无模拟性能结论。

[多架构镜像](https://docs.docker.com/build/building/multi-platform/)可通过 manifest list 或 OCI image index 将不同平台的 manifest 组织到统一引用下。相同标签可随时间移动，同一索引可在两台机器选择不同平台。复现需同时记录引用、摘要和实际平台。

## 为什么要重新安装 Python 包

ABI 规定二进制调用约定。wheel 的 Python、ABI、平台标签共同限制安装范围。macOS 原生库使用的格式和系统接口不同于 Linux。虚拟环境还可能带本机解释器链接与绝对路径。在目标 Linux 中重建环境，并用锁定哈希核对发行文件。

- `py3-none-any` 通常适用于多平台，传递依赖仍可能需要原生模块。`pydantic-core` 和 PyYAML 的锁文件中有 CPython 3.12 的 manylinux aarch64 候选。
- manylinux 提供 glibc 兼容基线。Alpine 常见的 musl 需要另查兼容性。本轮 Python 选择 Debian Bookworm Slim，Alpine 只承担基础验证。参阅[平台标签规范](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/)与[uv 平台说明](https://docs.astral.sh/uv/reference/policies/platforms/)。
- [NeMo 安装指南](https://docs.nvidia.com/nemo/guardrails/latest/get-started/installation-guide)说明 0.25.0 的 Python 范围。3.12 符合版本条件。主 wheel 为通用包，后续仍需验证增强依赖、系统库和 IORails 实际装配。优先验证仅用 wheel 安装，若失败再按明确缺口评估编译链与运行时库。

## 资源计划

统一内存由主机应用及虚拟化负载共享。Engine 本次看到 10 CPU 和 7.75 GiB 内存，HTTP 测试容器限制为 1 CPU 与 256 MiB。两者都是可用上限，不能据此推算应用吞吐。

|阶段|建议起点与调整信号，均未实测|
|---|---|
|3.2|保持当前 Desktop 配置。单 Worker 先测 1 CPU、512 MiB 的启动和请求峰值，有压力再调整|
|3.3|Native 与 Hybrid 顺序构建，观察缓存占用和峰值内存，避免同时下载两套依赖|
|3.5|先单 profile，再按实际峰值汇总多服务内存，预留虚拟机开销|
|5|从单节点 kind 开始，记录控制面空载占用后分配业务请求和限制|
|7|根据模型量化、上下文和缓存单独估算内存。先核实硬件后端可见性，再决定推理进程位置|

官方资料查阅于 2026-12-12。[兼容矩阵](../experiments/phase-3.1/compatibility-matrix.md) · [架构图](architecture.md)
