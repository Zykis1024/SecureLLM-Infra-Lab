# 开发与验证

[文档导航](docs/README.md) · [演示复现](docs/demo/README.md) · [发布检查](docs/release/README.md)

感谢你参与项目。私有准备期仅已有协作者能提交，公开后可从 Fork 向原库 main 发起 PR。请先阅读[社区准则](CODE_OF_CONDUCT.md)与[私下反馈说明](SECURITY.md)。提交前确认有权按 [Apache-2.0](LICENSE) 贡献，注明第三方来源、许可、AI 辅助范围和实际验证。请勿提交个人凭据、真实数据或未审阅的运行附件。

## First contribution · 第一次贡献

1. Reproduce with Mock using the [quick start](README.en.md). Use synthetic inputs only. Start from the current main branch.
2. Describe the expected behavior and smallest reproducible example. Use a feature or bug form for ordinary issues. Follow [SECURITY.md](SECURITY.md) privately for sensitive reports.
3. Include a regression test, update affected docs and run the checks below. Report any missing platform coverage and note third-party material or AI assistance.
4. Open a focused PR to main. By intentionally submitting a contribution you agree to contribute under [Apache-2.0](LICENSE), subject to its terms. Follow the [code of conduct](CODE_OF_CONDUCT.md).

外部提交以原库 PR 上的只读 CI 为准。个人 Fork 可本机复验，仓库绑定的制品和交付校验仅面向原库。测试无需供应商密钥，勿启用付费验证。依赖变更须同步核对锁文件、[第三方清单](THIRD_PARTY.md)和新增许可。

从已同步的 main 创建短期分支。业务逻辑放在 app，策略放在 config，默认回归放在 tests，需真实 SDK 的检查放在 integration。evaluation 维护评分工具，datasets 保存版本化标签，experiments 只收录审查过的实验依据，docs 保存设计和验收。

## 环境和检查

在仓库根目录使用 Python 3.12 和 uv，首次同步需依赖源或完整缓存。增强环境单独安装，勿改动全局环境。

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
UV_PROJECT_ENVIRONMENT=.venv-nemo uv sync --locked --extra nemo --no-build --cache-dir .uv-cache --python .venv/bin/python
uv lock --cache-dir .uv-cache --offline --check
uv pip check --cache-dir .uv-cache --python .venv/bin/python
uv pip check --cache-dir .uv-cache --python .venv-nemo/bin/python
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m pytest -q -W error tests
.venv-nemo/bin/python -m pytest -q -W error tests integration
.venv-nemo/bin/python -m pytest -q -W error integration -m nemo
```

下列检查使用临时身份和动态回环端口，需本机监听权限。不要传入真实身份材料。

```bash
.venv/bin/python -W error -m tests.live_audit
.venv/bin/python -W error -m tests.live_access
.venv-nemo/bin/python -W error -m tests.live_nemo
.venv-nemo/bin/python -W error -m tests.live_evaluation
.venv/bin/python -m evaluation validate
.venv/bin/python -m evaluation reproduce --first experiments/phase-2.6 --second experiments/phase-2.6/repeat
```

## 分支与 PR

1. 先确认工作区干净、远端正确，再快进本地 main。按用途使用 feat/、fix/、docs/ 或 chore/ 分支。
2. 用类型注解表达接口，明确错误、超时、关闭和日志边界。变更行为时增加对应测试，保持 native 可单独运行。按需更新文档与锁文件。
3. 只暂存已审查的路径，检查 `git diff --cached --check` 和内容差异。推荐 Conventional Commits，例如 `feat: add output checks`、`fix: preserve message order`、`docs: explain quotas`、`test: cover masked replies`。还可用 refactor、build、ci、chore、perf 标明意图。
4. 推送功能分支，默认向 main 提 PR，说明动机、范围、复现命令、实际结果、兼容性和限制。按[工作流](docs/git-workflow.md)检查远端规则与审查状态。合并、删除分支、发布和可见性变更分别遵循当次授权。
5. 区分本地检查和 GitHub Actions。当前 [CI](.github/workflows/ci.yml)在 Ubuntu 执行分层检查。实机容器与回环实验另行验证。

## 数据与证据

先按照[标注卡](datasets/security/v1/README.md)冻结合成样本，再运行[实验](docs/security-evaluation.md)。更正标签需另建版本并保留原因。临时输出放在 artifacts，提交前核对数据、配置、依赖摘要与执行提交。归档不得含认证信息或真实正文。参阅[安全维护说明](SECURITY.md)。

同步更新 README、变更记录和阶段报告。AI 辅助工作需在[开发记录](docs/ai-development-log.md)中区分用户要求、工具实际执行、人工复核和未验证事项。

## Phase 3.6 开发约定

从已同步的 main 创建独立主题分支。在仓库根目录用 make help 查找入口。准备本机 Python 3.12 和 uv，make setup-all 同步 .venv 与 .venv-nemo。提交前先 make check、make test，增强变更再 make test-enhanced 和 make test-nemo。入口变更要同步帮助和 tests/test_operations.py。

实机变更按[手册](docs/operations-runbook.md)核对 Desktop、镜像和配置。新克隆先 make dev-check，历史环境另跑 make verify。PR 区分未执行、受阻和通过，列出平台、来源、命令、退出与清理证据。报告使用相对链接，标明实测和模拟。新增独立阶段目录，不改历史归档，不提交 artifacts、私有日志或凭据。

## 当前容器测试

请先在干净提交运行 make setup-all、make build-current 和 make verify-current。涉及构建或来源变化时运行 make verify-final。新结论按新目录归档，保留原始来源和失败证据。[指南](docs/docker-fresh-clone.md)

## Python CI 复核

默认环境执行 make setup、make ci-fast。完整验收执行 make setup-all、make ci-full。检查新增目标的注册、帮助、返回码与 tests/test_operations.py。测试范围改变时审查 scripts/ops/ci_inventory.json。核验最新 PR 的 fast、default、enhanced、Python Quality Gate 和整体结论。不要使用先前提交、部分重跑或手动成功代替。[验收条件](docs/python-quality-gates.md)

## Phase 4.3 镜像变更

执行 make setup 和 make test-docker-ci。干净提交上运行 make ci-docker-repro，核实三种目标的来源、依赖、模式与回收。PR 和 main 还须 Docker Build CI 与 CI Quality Gate 成功。测试期间保持 HEAD 稳定。只提交脱敏摘要，禁止提交镜像包、缓存和本机原始记录。详见[运行手册](docs/docker-image-build-ci.md)。

## 容器集成变更

执行 make setup-all 与 make test-container-ci。提交干净工具版后执行 make ci-container-integration。保留 4.3 独立入口，改动交接时同步更新离线测试、收集下限、生产和消费回执。[完整流程](docs/docker-container-integration-ci.md)包含清理与退出约定。

## CI 报告变更

用项目 Python 3.12 执行 `make test-ci-evidence ci-fast ci-full`。修改字段时同步检查生产者、消费者、旧实验契约和最终门。提交脱敏摘要，禁止加入下载 ZIP。核对事件对应的完整 attempt，失败时须修复后完整重跑。参阅[复验说明](docs/ci-artifacts-and-evidence.md)。

## 版本改动与交付检查

提交前运行 `make version-check test-delivery ci-fast`。干净检出按[版本规则](docs/version-management.md)预览修改。保持原有工作流、测试收集和 4.5 报告兼容。下载验收须逐一核对两个制品及来源。合并代码不授予发布许可。不得把回环实例改成任意注册表或提交下载原件。

## CI/CD 验收

更改构建输入、交付证据或验收工作流时运行 `make ci-history test-acceptance ci-full`。变更测试清单时保留旧用例，审查逐文件计数。PR 和 main 分别检查运行与制品，详见[复验手册](docs/ci-cd-acceptance.md)。

## 本地 Kubernetes

变更集群模板后运行 `make test-kube`。在 Mac 上用干净提交复跑 `make build-current kube-verify`，记录四个服务检查与清理结果。不要提交 kubeconfig 或运行时身份材料。见[操作手册](docs/kubernetes-local.md)。

## Kubernetes 工作负载

修改部署清单或运行器时执行 `make test-workloads`，在支持的干净检出上按[操作手册](docs/kubernetes-workloads.md)运行独立演练。仅归档脱敏观测，保留本地状态目录的忽略规则。

## 滚动更新与回滚

修改实验时运行 `make test-reliability` 并按[手册](docs/kubernetes-reliability.md)复验。保留旧快照，区分远端离线契约测试与本地集群结果。

## Kubernetes 综合验收

涉及 Chart、路由、资源和伸缩时运行 `make test-kube-platform`，按[手册](docs/kubernetes-platform.md)在干净检出执行联合验收。不要提交本机工具、集群访问配置或测试身份。
