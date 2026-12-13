# 初始化与环境分层

从有完整 Git 历史的根目录开始。需要 GNU Make、Bash、uv、可用的 Python 3.12 及锁定依赖的下载或缓存。首次初始化前运行 `uv python find 3.12`，本机应已具备对应解释器。脚本可以从 uv 离线定位已安装的 3.12。不会安装系统工具。

|命令|作用|失败后核查|
|---|---|---|
|make setup|同步 .venv，包含开发测试工具|uv 版本和锁文件|
|make setup-nemo|同步 .venv-nemo，启用 nemo extra|平台 wheel 与空间|
|make setup-all|顺序完成两组并分别检查依赖|每步的 code 与 raw_exit|
|make doctor-python|检查解释器、锁、Ruff、pytest、SDK 与依赖|missing 字段|
|make doctor-docker|检查本地 Desktop 和固定镜像|Context 与实际 ID|
|make doctor|合并两类预检|不自动改动环境|

同步使用 [uv sync](https://docs.astral.sh/uv/concepts/projects/sync/) 的 --locked 和 --no-build。锁不一致时查明 pyproject.toml 与 uv.lock 差异，不隐式升级。重复同步会修正环境，勿在项目虚拟环境私装额外软件。`make test` 只需默认环境，`make verify-python` 需要两套。

实机路线针对 Apple Silicon 与本地 Docker Desktop。准备这两套环境并开启 Desktop 后运行 `make images`。镜像缺失时 `make doctor` 会报告缺项。干净的新克隆可使用 `make dev-check` 从当前提交构建和验证三个临时目标，需要 Dockerfile 固定基础输入及可访问的依赖或缓存。完成后临时标签删除。历史复现实验和手动 Compose 仍需原始固定镜像，详见[运行手册](operations-runbook.md)。

## Phase 3.7

Python 双环境不含镜像。新克隆在同步后独立构建，勿复制其他检出的 artifacts。旧镜像只用于历史模式。 参见[工作流选择](docker-workflows.md)。

## 4.1 平台边界

默认路径在 Ubuntu 和 Mac 上都能独立运行。先用 `make doctor-ci` 检查默认环境，再用 `make setup-all` 和 `make doctor-python` 验证增强环境。依赖与系统范围见 [Python 兼容性](python-ci-compatibility.md)。
