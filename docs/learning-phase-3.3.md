# Phase 3.3 · 三个镜像与双模式交付 60 问

复盘时先打开[实际构建定义](../Dockerfile)、[实测归档](../experiments/phase-3.3/)和[阶段报告](phase-3.3-report.md)。命令片段用于识别关键参数。完整入口见[工具说明](../scripts/docker/README.md)。

## 多阶段构建

### 1. 什么是 Multi-stage Build？

把安装工具与交付文件分开放。每个 FROM 开启一个阶段，阶段间可按需复制产物。本项目只取依赖环境，uv 留在 builder，可对照 `COPY --from=native-builder /app/.venv ./.venv`。

常见误区是以为所有阶段都会进入镜像。面试时用构建图指出最终目标继承了哪些层。

### 2. 为什么企业项目需要多阶段构建？

让开发工具和线上服务分开维护。构建过程和运行环境各有依赖集合。本项目三类交付物沿用同一套锁，可对照 `./scripts/docker/build-images.sh all`。

常见误区是给每个服务都装全套工具。面试时结合包清单解释维护收益。

### 3. Dockerfile 中为什么可以出现多个 FROM？

为不同工作安排独立起点。FROM 接受镜像或已有阶段名称。本项目服务共享端口与探针，批处理直接继承 runtime，可对照 `FROM runtime AS gateway`。

常见误区是将多个 FROM 当成自动合并。面试时解释继承和跨阶段复制。

### 4. 什么是 Builder Stage？

它是安装工作间，生成可转移产物。本项目把 SDK 和传递依赖装进 .venv，可对照 `FROM builder AS hybrid-builder`。

常见误区是让服务直接从 Builder 继承所有工具。面试时说明哪些构建依赖不随服务交付。

### 5. 什么是 Runtime Stage？

它规定启动时真实可用的文件、环境和用户。本项目固定工作目录及 UID 65532，可对照 `FROM python-base AS runtime`。

常见误区是只在构建层验证导入。面试时展示断网 import 和实际启动的区别。

### 6. `COPY --from` 的作用是什么？

从另一阶段或镜像精确取文件。本项目把 uv 提供给 builder，可对照 `COPY --from=uv-tool /uv /usr/local/bin/uv`。

常见误区是以为还会复制原阶段环境变量。面试时举例说明必须单独配置 PATH。

### 7. Docker Build 的 `--target` 参数有什么作用？

指定最终要导出的阶段，BuildKit 根据依赖关系求解。本项目可只构建增强服务，可对照 `--target hybrid`。

常见误区是认为命令只改变名字。面试时画出 hybrid 依赖的实际阶段。

### 8. 为什么构建工具不一定需要进入最终镜像？

运行时只需要安装结果，构建工具可以留在中间阶段。本项目工具负责验证后退出，可对照 `uv pip check --python .venv/bin/python`。

常见误区是删除工具却留下依赖它的启动脚本。面试时指出服务直接用 python 启动。

### 9. 多阶段构建一定能减小镜像吗？

是否缩小取决于最终文件集合及基础层。本项目旧版已临时挂载 uv，进一步压缩空间有限，可对照 `docker image inspect --format '{{.Size}}' securellm-gateway:native`。

常见误区是用阶段数量估算体积。面试时给出大小变化并说明基线。

### 10. 如何设计多个镜像共享的基础阶段？

先找相同的解释器和目录，再找各自不同的依赖。本项目统一系统和 Python，分别同步目标包，可对照 `FROM python-base AS builder`。

常见误区是把重型 SDK 放进公共基础层。面试时用安装组和运行阶段划清边界。

## 构建缓存

### 11. Docker Layer Cache 是什么？

构建器可以复用以前的步骤结果。命中要求操作及相关输入可复用。本项目观察同输入三次复建，可对照 `build-measurements.csv`。

常见误区是把缓存命中数当作包下载数。面试时解释 cached_steps 的统计范围。

### 12. BuildKit 是什么？

它是执行构建图的后端，处理步骤、缓存和导出。本项目本机 docker 驱动承载构建，可对照 `docker buildx inspect desktop-linux`。

常见误区是将 BuildKit 当作容器里安装的 Python 包。面试时说明 CLI 到后端的路径。

### 13. Buildx 与 BuildKit 有什么区别？

Buildx 提供构建命令，BuildKit 执行构建。本项目分开记客户端和后端版本，可对照 `docker buildx version`。

常见误区是混报两个版本。面试时解释为什么还要核对 Builder。

### 14. Cache Mount 是什么？

给安装工具一个可复用目录，构建层失效后仍可能复用下载结果。本项目缓存留在构建端，可对照 `UV_CACHE_DIR=/root/.cache/uv`。

常见误区是假设目录会随镜像发布。面试时对照虚拟环境路径说明。

### 15. `RUN --mount=type=cache` 如何使用？

在 RUN 期间接入具名缓存，多个任务可受控共享。本项目安装步骤串行使用同一缓存，可对照 `--mount=type=cache,id=${CACHE_ID},target=/root/.cache/uv,sharing=locked`。

常见误区是开启 --no-cache 参数给 uv 自己。面试时说明缓存目录必须与 uv 实际使用位置匹配。

### 16. Layer Cache 与 Cache Mount 有什么区别？

层命中直接复用结果，挂载缓存在步骤重跑时提供文件。本项目离线安装检验第二种复用，可对照 `--network=none --build-arg UV_OFFLINE=true`。

常见误区是只看第二次构建快就判定用了 uv 缓存。面试时分别给出两种缓存的实验证据。

### 17. 什么情况下构建缓存会失效？

操作、父层、相关参数或复制输入改变都可能导致重新计算。本项目锁变化影响依赖同步，可对照 `COPY pyproject.toml uv.lock ./`。

常见误区是认为所有阶段必然一起重建。面试时按依赖图分析受影响步骤。

### 18. 为什么修改应用源码后通常不需要重装依赖？

应用代码直到 runtime 才加入，依赖步骤没有读取源码。本项目临时副本增加注释，观察同步步骤，可对照 `COPY app/ ./app/`。

常见误区是先复制全部源码再安装依赖。面试时比较注释实验与同输入实验。

### 19. 为什么 `--no-cache` 不一定代表完全冷构建？

禁用层复用后，包缓存和本地基础镜像仍可能存在。本项目新分配项目缓存 ID 并披露基础层存在，可对照 `--no-cache`。

常见误区是把它写成全机无缓存。面试时列出各层初始条件。

### 20. 如何进行真实的 Docker 构建性能对照实验？

每次只改一个主要变量，并保留原始条件和时长。本项目测新缓存、复建、增量和离线重装，可对照 `./scripts/docker/benchmark-images.sh native`。

常见误区是用不同机器上的单次时间证明提速。面试时报告样本数、中位数与局限。

## Python 工程

### 21. 为什么 Python 项目适合使用 uv？

uv 将项目解析、锁定和环境同步集中到一个工具中。本项目构建和本地共用一个锁，可对照 `uv lock --check`。

常见误区是认为版本固定就保证整镜像逐字节一致。面试时说明锁的作用范围。

### 22. uv 如何管理 Python 虚拟环境？

uv sync 会让选定项目环境满足依赖选择。本项目在 Linux /app/.venv 安装，可对照 `UV_PYTHON=/usr/local/bin/python`。

常见误区是直接从 Mac 复制环境。面试时区分解释器来源和安装位置。

### 23. uv.lock 如何帮助构建可复现？

锁保存解析后的版本和分发信息，同一份锁可包含多个平台条件。本项目三目标用不同选择集，可对照 `uv sync --locked`。

常见误区是假定输出包集合必须相同。面试时结合 extras 举例。

### 24. `--locked` 和 `--frozen` 有什么区别？

locked 要求锁与项目保持一致，frozen 跳过新鲜度检查而沿用现有锁。本项目正式构建拒绝过期锁，可对照 `uv sync --locked --no-dev`。

常见误区是误以为 frozen 会自动纠正不一致。面试时讲清失败策略。

### 25. `--no-dev` 有什么作用？

关闭默认 dev 组，其他需要的依赖仍可能被选入。本项目增强服务保留 SDK，可对照 `--no-dev --extra nemo`。

常见误区是把 dev 中出现过的包全部禁止。面试时结合传递依赖说明。

### 26. Optional Dependencies 与 Dependency Groups 有什么区别？

extras 描述项目可选功能，依赖组适合本项目工具环境。本项目NeMo 作为可选功能，HTTPX 作为评测工具依赖，可对照 `--extra nemo --group evaluation`。

常见误区是混用 --extra 和 --group。面试时说明打包元数据与本地需要。

### 27. 为什么要单独管理评测依赖？

让直接使用的库有稳定声明。本项目评测显式导入 HTTPX，可对照 `evaluation = ["httpx>=0.28.1,<0.30"]`。

常见误区是靠 SDK 碰巧安装 HTTPX。面试时说明锁只改分组记录。

### 28. uv Cache 如何工作？

uv 保留可重复使用的分发和安装材料，减少重复获取。本项目离线重跑检验缓存是否足够，可对照 `UV_CACHE_DIR=/root/.cache/uv`。

常见误区是认为缓存永久保留。面试时说明可回收性和失败处理。

### 29. `UV_LINK_MODE=copy` 有什么作用？

将包复制进环境以避免跨挂载点硬链接问题。本项目缓存目录与 .venv 分离，可对照 `UV_LINK_MODE=copy`。

常见误区是把 copy 当清理缓存。面试时解释最终文件生命周期。

### 30. 为什么跨阶段复制 Python 虚拟环境需要匹配解释器和系统库？

虚拟环境可能含绝对路径、解释器链接和本地扩展。本项目两个阶段共用 Python 3.12 Slim 和相同路径，可对照 `/app/.venv/bin/python`。

常见误区是仅凭 CPU 一致判断 ABI 兼容。面试时结合真实模块导入与启动验证。

## NeMo 与 AI Infra

### 31. NeMo Guardrails 在当前项目中是什么组件？

现有项目用它执行输入与输出检查，SDK 提供 IORails 生命周期和决策接口。本项目NemoAdapter 在应用启动时初始化，可对照 `app/security/nemo.py`。

常见误区是把 SDK 导入当成运行证据。面试时给出审计事件里的引擎字段。

### 32. NeMo Guardrails 与大语言模型有什么区别？

Guardrails 组织检查流程，大语言模型负责文本生成。本项目本轮用可信合成标记与 Mock 实现离线验证，可对照 `config/nemo/markers.yaml`。

常见误区是将框架版本当作模型参数规模。面试时解释为什么没有下载模型。

### 33. Native 和 Hybrid 模式分别承担什么职责？

原生运行项目规则，增强在原生允许后追加 SDK 检查。本项目审计从 v2 变为 v3，可对照 `SECURELLM_GUARDRAILS_MODE=hybrid`。

常见误区是要求两个模式的所有结果相同。面试时用预设差异说明契约。

### 34. 为什么 Hybrid 需要更多 Python 依赖？

功能扩展会引入 SDK 的传递依赖。本项目两个目标分别安装 15 和 67 个运行包，可对照 `uv sync --locked --no-dev --extra nemo`。

常见误区是认为只增加一个主包。面试时把依赖清单和体积关联。

### 35. 为什么 AI 组件常被拆分成多个镜像？

服务和批任务使用不同生命周期，拆分可独立选择启动命令和依赖。本项目两个网关提供端口，评测任务完成就退出，可对照 `./scripts/docker/build-images.sh evaluation`。

常见误区是给批任务也加 HTTP 探针。面试时从交付对象和失败处理展开。

### 36. 为什么 Linux ARM64 需要单独进行兼容性验证？

ARM64 确定指令集，系统和二进制接口仍可能不同。本项目Linux aarch64 和 macOS arm64 分别验证，可对照 `platform.machine()`。

常见误区是用 Mac 安装证明 Linux 兼容。面试时列出锁、wheel、导入和运行四层证据。

### 37. 什么是 Python Wheel？

Wheel 是可安装的 Python 分发格式，标签表达解释器、ABI 和平台兼容性。本项目查看 SDK 和传递包是否提供适用分发，可对照 `uv.lock`。

常见误区是只检查主包。面试时举纯 Python 和扩展模块的差异。

### 38. 什么情况下会发生源码构建？

只提供源码或没有可用 wheel 时，工具可能尝试本地构建。本项目本次选择在缺少 wheel 时失败，可对照 `--no-build`。

常见误区是默认构建工具都在 Slim 镜像里。面试时说明如何定位首个缺包。

### 39. 如何确认容器中的 NeMo SDK 真正完成初始化？

让组件经历真实启动、决策和停止。本项目断网实例验证 SDK 0.25.0 及启动钩子，可对照 `./scripts/docker/inspect-hybrid.sh`。

常见误区是只打印版本。面试时结合正式请求给出第二层证据。

### 40. 为什么镜像里安装了 SDK 仍然需要真实 HTTP 验证？

安装只能说明文件存在，服务还需要配置、路由和执行链正常。本项目对照两轮各 24 个场景，可对照 `./scripts/docker/test-hybrid.sh`。

常见误区是只看健康页。面试时用输入、输出的引擎顺序说明。

## 镜像与复现

### 41. Docker Image Tag 是什么？

标签是便于人读的可变名称。本项目保留提交前缀标签供回查，可对照 `securellm-gateway:hybrid`。

常见误区是把 latest 当永久版本。面试时说明覆盖前怎样核对归属。

### 42. Image ID 是什么？

本地引擎以 ID 选择已加载制品，具体对象随存储实现而异。本项目验收按 ID 启动，可对照 `docker image inspect --format '{{.Id}}' securellm-gateway:hybrid`。

常见误区是混同本地 ID 与远程发布记录。面试时给出实际检查路径。

### 43. Image Digest 是什么？

摘要针对确定的字节对象计算，使用前需说明对象类别。本项目基础引用按摘要锁定，可对照 `FROM python:3.12-slim-bookworm@sha256:…`。

常见误区是把索引与单架构清单当同一对象。面试时说出平台选择如何发生。

### 44. 什么是 OCI Image？

OCI 规范描述容器镜像的互操作格式，包含配置、清单和层。本项目用标准标签关联提交，可对照 `org.opencontainers.image.revision`。

常见误区是把标签当作签名保证。面试时说明本项目只做追溯。

### 45. 什么是 Image Manifest？

清单描述配置和有序文件层，索引可引用多个平台的清单。本项目区分基础镜像索引和本地导入结果，可对照 `docker buildx imagetools inspect IMAGE`。

常见误区是误以为本地构建等于已发布。面试时说明制品比较的边界。

### 46. 什么是 Image Configuration？

镜像配置承载运行默认值及其他元数据。本项目检查用户、启动命令及模式，可对照 `docker image inspect --format '{{json .Config.Cmd}}' securellm-gateway:native`。

常见误区是把选取的 Config 字段哈希称为完整配置摘要。面试时指出比较字段范围。

### 47. RootFS Layer 和 DiffID 有什么关系？

文件层是增量内容，DiffID 按解压后的层数据计算。本项目保持顺序比较每层，可对照 `docker image inspect --format '{{json .RootFS.Layers}}' securellm-gateway:native`。

常见误区是只比较层数。面试时区分压缩分发摘要。

### 48. 为什么相同源码可能生成不同 Image ID？

构建时生成文件、时间、历史和额外证明都可能改变标识。本项目使用提交时刻并分开保存两次结果，可对照 `SOURCE_DATE_EPOCH`。

常见误区是在没有原始证据时断言具体成因。面试时先定位首次不同的比较层级。

### 49. 什么是可复现构建？

先定义要复现的对象与条件，再比较多次独立产物。本项目记录输入、依赖、应用、行为、层和 ID，可对照 `./scripts/docker/verify-reproducibility.sh native`。

常见误区是将测试通过等同字节相同。面试时逐层陈述能支持的结论。

### 50. 如何通过 Git Commit 追踪容器镜像？

完整提交和文件清单共同定位代码来源。本项目构建源早于证据和合并提交，可对照 `git show dba0d22:Dockerfile`。

常见误区是把最终 main 回填成历史构建源。面试时演示重算摘要而非只看标签。

## 工程和面试

### 51. 如何分析 Docker 镜像体积？

先看逻辑大小，再看依赖、文件树和层。本项目按镜像列出 .venv、app 和 config 字节，可对照 `docker history securellm-gateway:native`。

常见误区是只比较包个数。面试时指出最大体积来源。

### 52. 为什么镜像大小与实际磁盘占用不同？

不同镜像可以共享层，本机还另存缓存。本项目两个服务可复用基础镜像层，可对照 `docker system df`。

常见误区是将多个 Size 简单相加。面试时分清逻辑、独占和传输体积。

### 53. 如何判断镜像优化是否有效？

同等功能下衡量体积、时间、运行成本与维护性。本项目Native 去掉运行时无用的项目清单和锁，可对照 `image-comparison.csv`。

常见误区是拿额外 SDK 的成本评判原生优化。面试时说明节省绝对值和比例。

### 54. 如何比较 Native 与 Hybrid 的资源开销？

控制平台与资源限制后逐项观测。本项目服务同用一核和 1 GiB，可对照 `resource-observations.csv`。

常见误区是把单次采样当峰值。面试时报告采样时点与局限。

### 55. 为什么批处理镜像可以不暴露 HTTP 端口？

批任务的结果由文件和退出码交付。本项目在无网络容器中校验 60 条样本，可对照 `python -m evaluation validate`。

常见误区是给任务添加无关端口。面试时解释任务失败如何传递。

### 56. 如何设计独立 Evaluation Image？

固定输入、命令和可导出输出目录。本项目容器内生成结果，退出后按 ID 导出，可对照 `./scripts/docker/test-evaluation.sh`。

常见误区是挂载整个项目读取 Git。面试时讲清非 root 输出和提交注入。

### 57. 如何验证容器化前后的业务行为一致？

固定合成样本，先验证各端契约，再比较稳定字段。本项目校验时间、UUID 和限流头后比对审计，可对照 `scripts/docker/parity.py`。

常见误区是丢弃全部动态字段不验证。面试时给出两模式各自分母。

### 58. 如何解释镜像构建缓存命中对 CI/CD 的影响？

流水线可以复用依赖步骤，临时执行器还需单独安排缓存存取。本项目这里只测本机，CI 保持原工作流，可对照 `build-measurements.csv`。

常见误区是将本机缓存耗时外推到远端。面试时区分现状与 Phase 4 计划。

### 59. 如果 NeMo 在 Linux ARM64 上安装失败，应该从哪些方面分析？

先查解释器与分发条件，再看动态库、权限和配置。本项目用锁定 wheel 和真实 SDK 预构建隔离故障，可对照 `--platform linux/arm64`。

常见误区是跳过 SDK 初始化却宣布成功。面试时用已记录的架构和调用日志定位。

### 60. 如何在面试中完整介绍本项目的多阶段构建与双模式交付？

从目标、实现、证据和限制四点组织讲述。本项目一份 Dockerfile 生成三种目标，分别用回环请求和离线任务验收，可对照 `docs/phase-3.3-report.md`。

常见误区是把 Mock 写成真实模型推理。面试时给出 44/44、48/48 和两轮 60 条数据集的准确含义。
