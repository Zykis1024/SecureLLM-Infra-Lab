# Phase 0 与 Phase 1 开发及验收报告

2026-12-12 · macOS ARM64 本机执行。结论限于本机、锁定依赖和合成请求。

## Phase 0 · 环境和可行性

启动前 `ls -la` 只看到目录自身和父目录，`git status --short --branch` 报告尚无仓库。以 `git init -b main` 初始化本地仓库。环境审查时仅初始化本地 Git。新增 [.gitignore](../.gitignore)、[架构与里程碑](architecture.md)，通过 [pyproject.toml](../pyproject.toml) 与 [uv.lock](../uv.lock) 落实独立环境方案。

|检查命令|本次观测|判断|
|---|---|---|
|`sw_vers`、`uname -sm`|macOS 27.2.1，26B131，Darwin arm64|原生 ARM64|
|`sysctl hw.model machdep.cpu.brand_string hw.memsize hw.ncpu`|Mac17,3，Apple M5，25,769,803,776 字节，10 核|24 GiB 统一内存|
|`memory_pressure -Q`、`vm_stat`|系统报告 free percentage 65%，页大小 16 KiB，空闲页 9,513|一次性快照。系统百分比与完全空闲页口径不同，不能当作可分配给模型的容量。|
|`df -h .`|所在卷 926 GiB，可用 668 GiB|足够本次开发|
|`python3 --version`、`python3.12 --version`|3.9.6、3.12.15|显式选择已安装的 3.12.15 arm64|
|`uv --version`、`git --version`、`brew --version`|uv 0.13.1，Git 2.54.0，Homebrew 7.0.11|无需修改全局环境|
|`command -v docker docker-compose`、`docker compose version`|PATH 未找到命令，常见安装位置未见 Docker Desktop|ARM64 容器运行检查阻塞，未安装系统软件|
|`command -v kind kubectl ollama`|PATH 未找到|后续实施时再核对|

**已实现且测试通过**。原生 Python 开发环境、本地 Git 初始化、锁定依赖、架构和阶段计划均已落地。检查过忽略规则和依赖一致性。当前 Mac 可承担本次 Mock 开发。

**阻塞**。详细计划中的 Docker ARM64 实跑检查需先具备容器运行环境。若后续安装，先确认用户授权、适用许可、版本与系统要求，再验证 Docker、Compose 和 ARM64 容器。**私有仓库已创建**。经项目所有者确认，在 GitHub 上创建了 [Zykis1024/SecureLLM-Infra-Lab](https://github.com/Zykis1024/SecureLLM-Infra-Lab)。公开发布仍需单独确认。

### 兼容性矩阵

来自已安装的包元数据、锁文件与当前测试。下限是包的 Python 要求，项目只验证了 3.12.15。

|组件|锁定版本|Python 要求|本机证据|
|---|---|---|---|
|FastAPI|0.165.2|≥3.11|路由、校验、异常与 OpenAPI|
|Pydantic|2.14.4|≥3.10|嵌套消息、边界与响应|
|Uvicorn|0.56.0|≥3.11|真实回环端口启动和退出|
|HTTPX|0.29.0|≥3.10|ASGITransport 进程内请求|
|AnyIO|4.16.0|≥3.10|asyncio 测试运行|
|pytest|9.2.0|≥3.10|两组测试通过|
|Ruff|0.17.7|≥3.7|检查与格式通过|

选择已有补丁发布的 FastAPI 0.165 系列作为起点，排除本次核对时刚发布的 0.166–0.168。其余直接包限定兼容范围，以锁文件固定可复现的组合。已检查锁文件中 wheel 来源为 files.pythonhosted.org 且含 SHA-256，安装禁止源码构建。解析的 25 个条目含项目本身和条件依赖，macOS 实装 23 个包。这些检查不构成完整供应链审计。NeMo、Docker、kind、vLLM-Metal 的官方依据与备选方案见[技术选型](architecture.md)，均未实测。

## Phase 1 · 实现和测试证据

- `app/__init__.py` 声明应用包，`app/schemas.py` 定义请求和响应，`app/adapters.py` 提供协议、Mock 和限时调用，`app/main.py` 装配路由并统一错误。
- `tests/conftest.py` 管理异步测试后端和日志捕获，`tests/test_adapters.py` 验证模型边界，`tests/test_api.py` 验证 API 契约。
- [README](../README.md)、[学习说明](learning.md)、[AI 记录](ai-development-log.md) 分别记录复现步骤、代码练习与贡献边界。

### 实际命令与结果

```bash
uv lock --cache-dir .uv-cache --no-build --python python3.12 --default-index https://pypi.org/simple
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
uv lock --cache-dir .uv-cache --offline --no-build
uv lock --cache-dir .uv-cache --check --offline
uv pip check --cache-dir .uv-cache
.venv/bin/ruff check app tests
.venv/bin/ruff format --check app tests
.venv/bin/python -m pytest -q -W error tests/test_adapters.py
.venv/bin/python -m pytest -q -W error tests/test_api.py
.venv/bin/python -m pytest -q -W error
```

第三条命令用于把已安装的 AnyIO 明确列为测试依赖后更新锁文件。日常安装只需 README 的同步命令。

|验收项|状态|观测|
|---|---|---|
|锁与依赖|已实现且测试通过|锁文件与配置一致，23 个安装包兼容|
|Ruff|已实现且测试通过|All checks passed!，7 files already formatted|
|单元测试|已实现且测试通过|6 passed in 0.07s。确定性、成功补试、失败上限、实际异步取消|
|API 集成|已实现且测试通过|23 passed in 0.14s。校验、响应、并发隔离、日志、错误、接口文档|
|合并执行|已实现且测试通过|29 passed in 0.14s，警告按错误处理|
|临时空环境|已实现且测试通过|复用本机 wheel 缓存，独立安装后 29 passed in 0.68s，真实 HTTP 复验通过|

上述耗时为不同次测试的输出，不能当成模型延迟或性能基准。最初的 28 项全通过后又补充了并发隔离测试。

### 真实 HTTP 手动验证

```bash
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

在另一终端运行过以下命令。

```bash
base=http://127.0.0.1:8000
curl --noproxy '*' -sS -w ' HTTP %{http_code}\n' "$base/health"
for body in '{"model":"mock","messages":[{"role":"user","content":"你好"}]}' '{"messages":[]}' '{"messages":'; do
  curl --noproxy '*' -sS -w ' HTTP %{http_code}\n' -H 'Content-Type: application/json' -d "$body" "$base/v1/chat/completions"
done
curl --noproxy '*' -sS -o /dev/null -w 'docs HTTP %{http_code}\n' "$base/docs"
```

|项目|观测|
|---|---|
|健康检查|200，`{"status":"ok"}`|
|正常聊天|200，`chatcmpl-c9cf24bb38ef4014b887d292b6f80e4a`，`Mock: 你好`|
|消息为空|422，`invalid_request`|
|JSON 残缺|400，`invalid_json`|
|文档入口|200，仅检查 HTTP 响应，未验证浏览器交互|

复验使用 Python TemporaryDirectory，仅复制 app、tests、pyproject.toml、uv.lock，排除字节码。在临时目录运行同一条 uv sync 命令，缓存路径指向原项目的 .uv-cache，追加 `--offline`。重跑 pytest 和 Uvicorn，用标准库逐项断言上述状态、聊天内容和错误码，另查 `/openapi.json` 返回 200。两次服务均已关闭。未进行另一台机器或无缓存跨平台验证。

### 失败并记录原因

- 初次硬件查询、Git 元数据写入、默认 uv 缓存、网络和回环端口均遇到沙箱限制。缓存移入项目，受限操作在获准的环境完成。PyPI 元数据查询一度传输中断，后用 uv 解析结果和本机元数据交叉核对。
- 导入同步 TestClient 触发 StarletteDeprecationWarning。切换到 HTTPX 的异步 ASGITransport 后在 `-W error` 下通过。
- Docker 命令不可用，容器验证仍阻塞。本次没有修改系统安装，也没有下载模型。

**阶段结论**。Phase 1 本地 Mock 范围通过。502 和 504 通过替身模拟，实际异步取消另有单测。当前无真实模型、网络重试实测、内容保护、完整 OpenAI 兼容或生产保障。日志检查覆盖所测合成样本。后续先完成 Phase 2 的规则和合成样本，再评估可选模型策略。
