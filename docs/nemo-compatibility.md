# NeMo Guardrails 兼容性记录

[Linux ARM64 实测](docker-hybrid-image.md)使用 Python 3.12.16、NeMo Guardrails 0.25.0 与断网初始化。Hybrid 与 Evaluation 均安装 67 个包。Native 不安装 SDK。下面的宿主环境记录单独保留。

2026-12-12 · Apple M5 · 24 GiB · macOS 27.2.1 arm64 · uv 0.13.1

## 版本与环境

核查 [PyPI 发布记录](https://pypi.org/project/nemoguardrails/0.25.0/)、[官方安装说明](https://docs.nvidia.com/nemo/guardrails/latest/get-started/installation-guide)和[上游仓库](https://github.com/NVIDIA-NeMo/Guardrails)。查询时稳定版本为 0.25.0，支持 Python 3.11–3.13，项目限制 3.12。实际仅试装及验证这一版本。PyPI 主 wheel 为 py3-none-any，平台相关依赖也通过本机 wheel 安装，未从源码构建。

|项目|默认|增强|验证|
|---|---|---|---|
|Python|3.12.15|3.12.15|原生 ARM64|
|FastAPI / Starlette|0.165.2 / 1.10.0|相同|启动、路由、生命周期|
|Pydantic / PyYAML|2.14.4 / 6.0.4|相同|配置快照、请求校验|
|HTTPX / Uvicorn|0.29.0 / 0.56.0|相同|两套环境的真实服务|
|pytest / Ruff|9.2.0 / 0.17.7|相同|测试与格式检查|
|nemoguardrails|未安装|0.25.0|确认 IORails 类型，输入输出各有通过和拒绝证据|
|已安装包|24|71|各自 uv pip check 通过|
|目录占用|52 MiB|224 MiB|测试后分别使用 du -sh 观察，含缓存和链接影响|

## 依赖与许可

新增直接可选依赖 nemoguardrails 0.25.0（Apache-2.0）。本机新增 47 个包，含 46 个传递依赖。uv.lock 从 26 项增加到 74 项，已有包版本逐项比较无变化。锁文件也记录其他平台的条件依赖。

按本机安装包元数据及随包 LICENSE 核对。主要新增 fastembed 0.9.1、tokenizers 0.23.3、huggingface-hub 1.33.0（Apache-2.0），onnxruntime 1.32.0、py-rust-stemmers 0.1.8、jsonschema 4.26.0（MIT），protobuf 7.37.0（BSD-3-Clause）。NumPy 2.5.5、aiohttp 3.14.5 和 tqdm 4.70.1 等包含组合许可，分发前需按具体产物复核声明。本次未安装 torch、CUDA 或训练套件，未调用向量模型。

## 验证顺序与复现

先创建 .venv-nemo，以 uv pip install --only-binary :all: 安装指定版本和工程依赖，核对导入、配置、实例、独立检查及 238 项基线。首次离线解析锁文件缺少 aiohttp 的元数据，联网访问官方 PyPI 补齐后生成统一锁文件。没有降低原生依赖版本。日常使用 [README](../README.md) 的锁定安装命令。

以两个独立空临时目录设置 UV_PROJECT_ENVIRONMENT，使用同一 Python 3.12 解释器和本机缓存运行 uv sync --offline --locked --no-build --cache-dir .uv-cache。增强环境附加 --extra nemo。默认环境 284 项，增强环境 301 项，均通过。未测试新设备首次联网安装。

## 运行时观察

独立 Python 进程以 perf_counter 在已预热文件缓存、已导入项目适配器的条件下各取一次。导入 Guardrails 与 RailsConfig 用时 173.667 ms，构造配置与启动实例共 14.638 ms。一次简短输入 ALLOW 为 0.430 ms，输出 ALLOW 为 0.093 ms。最早一次探索性导入约 2.98 秒，不能据此推断稳定延迟或吞吐。未测峰值内存。

在新子进程安装 Python 审计钩子，记录并阻止 socket.connect、socket.getaddrinfo、socket.sendto。随后导入、创建、启动、分别执行输入和输出的通过与拒绝、关闭，记录为零。SDK 使用统计已在导入前关闭。运行无需云端密钥，没有配置外部模型或下载模型权重。该测试不覆盖原生库直接发起的系统调用，也不包含安装流量和 Swagger 浏览器静态资源。

## 已解决问题

- 0.25.0 读取内置默认字段时在严格警告模式触发 DeprecationWarning。仅在固定版本的 RailsConfig 构造期间按模块、类别和具体消息过滤这一条。其余测试仍使用 -W error。
- 首次隐私检查把合法原生策略编号当成消息标记。修正为检查带方括号的正文标记并保留其他正文、响应和凭据断言。计数在 lifespan 关闭时写到临时文件，避免 Uvicorn 退出信号影响记录。
- SDK 子日志器测试曾显示原警告传播。改为在源日志器安装幂等过滤器，复跑单独及组合用例，固定警告仅出现一次。未知插件或新版本要重新检查。

结论限上述设备、版本和确定性规则。详见[阶段验收](phase-2.5-report.md)。
