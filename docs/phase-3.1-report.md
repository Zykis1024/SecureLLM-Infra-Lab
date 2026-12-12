# Phase 3.1 · Docker 环境验收

**2026-12-12 · 核心检查通过。** 基线 `56e8b3989edd714812cae89375509174271a14b3`，分支 `infra/docker-environment`（[PR #8](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/8)，以 GitHub 合并记录为准），双轮验证提交 `364b12cb9ae91bdb671b411dfe6937c8a2006fe6`。范围为本地运行环境和默认依赖。正式 FastAPI 镜像待 3.2。

## 安装与平台

本机初查未检测到 Desktop、Docker CLI 或替代运行时。用户授权安装后，从 Docker 官方 Apple Silicon 渠道下载 4.102.0（247973），SHA-256 与官方校验和一致。磁盘映像、Docker Inc 签名与 macOS 公证通过。安装至系统应用目录，用户本人确认许可并完成引导。安装映像已卸载且下载文件已清理。未手动切换 Context、启用特权容器或更改全局资源上限。

|对象|实测|
|---|---|
|主机|Apple M5，macOS 27.2.1 arm64，10 核，24 GiB，初始可用磁盘 668 GiB，虚拟化可用|
|客户端与服务端|CLI 29.10.1 darwin/arm64，Engine 29.10.1 linux/arm64，API 1.57，desktop-linux|
|虚拟机|Linux 7.0.14-linuxkit，overlayfs，cgroup v2，10 CPU，8,319,430,656 字节内存。VMM 实现未确认|
|工具|Compose 5.8.1，Buildx 0.39.0，内置 docker 驱动，BuildKit 0.35.1|
|镜像|hello-world:latest、alpine:3.22、python:3.12-slim-bookworm，均为 Linux ARM64，见[摘要](../experiments/phase-3.1/image-inventory.json)|

## 两轮实测

在项目根和仓库外分别执行[脚本](../scripts/docker/)。每轮 14 项通过，详见[逐项退出码与耗时](../experiments/phase-3.1/docker-validation.json)。临时 Compose 配置通过解析，临时镜像完成构建、加载、执行与标记核验。构建检查整段耗时分别为 485 和 422 毫秒，包含命令开销和运行验证，已有基础镜像与缓存，未测冷构建。

同容器停止、重启后可写文件保留，删除后新实例无旧文件。卷可跨实例读取且摘要一致。只读目录拒绝写入。HTTP 仅发布到动态回环端口，200 与正文一致，同网容器按别名读取成功。停止及删除后原端口不可达。自动分配降低端口冲突风险，未占用用户已有服务端口。

|临时 HTTP 容器|CPU|内存 / 上限|网络收发|块读写|PIDs|
|---|---|---|---|---|---|
|第一轮|0.02%|16.79 / 256 MiB|2.37 / 1.5 kB|0 B / 1.93 MB|1|
|第二轮|0.02%|17.31 / 256 MiB|2.8 / 1.5 kB|0 B / 1.93 MB|1|

Inspect 与 cgroup v2 同时核对 1 CPU、256 MiB 限制。上表是单次抽样，未测峰值与应用吞吐。两轮后本次标签对应容器、网络、卷、临时镜像均为零。保留后续可复用的三个官方镜像，Docker 报告 226.9 MB，构建缓存当时 4.19 MB。应用目录约 2.1 GiB。上述口径不能相加推断实际磁盘净增量。

## 依赖和回归

临时 CPython 3.12.16 容器通过 UTF-8、JSON、asyncio 和 HTTP 检查。uv 0.13.1 按锁定哈希安装默认和开发依赖，pip check、导入及 Ruff 版本命令通过。[兼容矩阵](../experiments/phase-3.1/compatibility-matrix.md)标明验证深度。主机原有环境和 uv.lock 保持不变。

|主机回归|基线|开发后|
|---|---:|---:|
|默认|325|339|
|增强|343|357|
|NeMo 专项|18|18|

集合重叠，均通过。锁文件、双环境依赖、Ruff、60 条样本和历史双轮归档核验通过。数据 SHA-256 仍为 `6f27470e6c9041f37e1dfa34194e14d0e3f6fc28537e01678dc7b719085d13a3`。

初版离线用例有两项失败。管道使模拟的退出码 37 变为 1，已分开捕获与匹配。临时镜像名冲突用例曾进入构建调用，已显式终止并修正替身匹配。14 项离线测试最终通过。Bash 语法通过，ShellCheck 未安装，未执行。未安装额外全局检查工具。

## 交付边界

只记录版本、镜像身份和合成数据验证结果。未提交个人路径、原始诊断、身份配置和临时日志。AMD64 仅有 Builder 声明，Linux NeMo 仅作候选文件分析。Compose 多服务、正式应用启动、性能和 Kubernetes 均未验证。当前具备开始 Phase 3.2 的基础条件。

[验证流程](docker-validation.md) · [使用限制](docker-environment.md) · [主线历史](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commits/main/)
