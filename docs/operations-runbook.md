# 值班手册

下列命令从仓库根目录运行。默认 make 仅显示帮助。按工作目的选择一组，不要把多组同时提交到不同终端。

## 首次准备

```bash
make help
uv python find 3.12
make setup-all
make doctor-python
make verify-fast
```

如缺少工具，见[环境准备](environment-management.md)。日常运行 `make check` 和 `make test`，改动增强链路再执行 `make test-enhanced` 与 `make test-nemo`。先 `make format-check`，明确需要改写 Python 文件时才用 `make format`。

## 选择镜像工作流

已安装并启动本机 Desktop 后执行 `make images`。有历史正式镜像时用 `make doctor`、`make build`、`make inspect` 核验。固定版本来自 dba0d2236f6a，详见[历史构建清单](../experiments/phase-3.3/build-manifest.json)。build 报 REUSED 表示确认原件可用。

新克隆缺少这些镜像时，使用 `make dev-check` 在干净提交上独立构建并测试临时镜像。不会给本次产物冒用历史标签。若要继续历史 Compose，需要从原实验环境取得匹配的本地镜像并重新核验。缺少原件时止于当前源码路线，不要修改实验 JSON。原[独立脚本](../scripts/docker/README.md)仍可使用。

## 手动网关

```bash
make compose-validate
make up-native
make health
make down
make up-hybrid
make health
make down
make up-dual
make status
make ports
make health
make logs TAIL=30
make stats
make restart
make ports
make recreate
make health
make down
make status
```

任何一步失败应先检查 `make diagnose`，参考[排障手册](troubleshooting.md)。不要向 Mock 提交真实信息。手动地址仅对当前运行有效。

## 验收和收尾

```bash
make reproduce
make integration
make evaluate
make verify
make clean-dry-run
make clean
```

reproduce 对照已有双轮结果，evaluate 在断网任务容器中执行评测。verify 包含完整 Compose 流程，已跑过的单项会再次执行。检查控制台 Evidence 指向的 summary.json、非零退出与项目清理标记。只留脱敏归档。

## Phase 3.7

新检出先 make build-current 和 make doctor-current。如需常驻网关使用 make up-current-dual，结束后 make down。使用历史命令前核对原件。 参见[工作流选择](docker-workflows.md)。

## 新工作区的最短诊断路径

先 `make platform` 识别系统，再 `make doctor-platform` 确认引导工具。执行 `make setup` 后用 `make doctor-ci` 排查默认环境。`make capabilities` 查看可选能力，`make verify-platform` 复验平台入口。Linux 上不要用 Desktop 镜像管理代替这些预检。[命令清单](makefile-platform-support.md)
