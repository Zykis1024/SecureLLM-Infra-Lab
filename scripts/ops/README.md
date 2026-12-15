# Local operations

From the root, start with `make help` and `make setup-all`. For structured output run `scripts/ops/run.sh status --json`. Select a literal target from tasks.py. The shell wrapper chooses a local interpreter, the CLI executes a plan and core.py bounds subprocesses and protects paths. services.py manages the manual project only. environment.py checks pinned artifacts separately from temporary source builds.

Add a public name to the Makefile, task registry and tests together. Keep the help path independent of Docker. Never print a child process stream directly. See the [runbook](../../docs/operations-runbook.md), [diagnostic codes](../../docs/logging-and-diagnostics.md) and [offline tests](../../tests/test_operations.py).

## 3.7 发布记录

release.py 对照 HEAD、文件、引擎 ID 和标签。先 make build-current，随后 make verify-current 或 make verify-final。失败时检查步骤 code 和 cleanup，勿仅依赖外层 make 的退出值。[运行说明](../../docs/docker-recovery.md)

## 4.1 Portable entry points

Use `make platform` for host facts and `make capabilities` for optional components. Run `make doctor-platform` before setup and `make doctor-ci` after default setup. `make test-platform` covers platform behavior. `make verify-platform` runs both preflights and the platform suite. See [command coverage](../../docs/makefile-platform-support.md).

## 4.2 Python CI

Run make setup before ci-fast or ci-default. Run make setup-all before ci-enhanced, ci-evaluation or ci-full. Use make test-ci for isolated workflow contracts. ci_suite.py records counts and collection digests. Review ci_inventory.json alongside changes to test files. ci_report.py binds the validated plan to one Actions run. See the [gate contract](../../docs/python-quality-gates.md).

## Image CI

After make setup, run make test-docker-ci offline. Use ci-docker-preflight, ci-docker-build or ci-docker-repro through Make on a clean checkout. image_ci.py owns temporary image tags, imports the existing staging and comparison contracts and emits a receipt after cleanup. No image is published. See [image checks](../../docs/docker-image-verification.md).

## Container CI

Run make setup-all, make test-container-ci, make ci-container-preflight and make ci-container-integration from a clean checkout. The enhanced interpreter runs container_ci.py. The coordinator holds round two references until project cleanup. Only a complete run exports the joint receipt. See the [runtime contract](../../docs/container-integration-contracts.md).

## 4.5 报告

默认环境提供 test-ci-evidence、ci-cache-plan、ci-evidence-pack、ci-evidence-verify。后两者从环境读取明确路径，缺失即失败。运行参数和摘要口径见[说明](../../docs/ci-artifacts-and-evidence.md)。不要转发整个宿主环境给子进程，托管构建使用限定事件字段和独立临时目录。

## 4.6 隔离交付

versions 负责只读投影。delivery_policy 限定本轮许可，upstream 校验明确提供的主线快照。registry 与 transport 只接触本轮回环实例。delivery 负责准备、切换和恢复。delivery_record 仅用标准库验证内容。见[命令矩阵](../../docs/makefile-platform-support.md)和[回退](../../docs/rollback-runbook.md)。入口报告 code 0 成功，2 参数问题，3 环境缺失，4 契约拒绝，6 子命令或校验异常，124 超时。外层 make 可统一返回 2，排查时先读首个失败步骤。

## 4.7 Joint acceptance

Run `make ci-history test-acceptance` from the root. For the original pair of ZIP files provide CI_ZIP, DELIVERY_ZIP, MANIFEST, ARCHIVE, DELIVERY_SHA256 and DELIVERY_ARCHIVE to `make ci-acceptance`. Check the reported source against the trusted run. See the [runbook](../../docs/ci-cd-acceptance.md).

## 5.1 Local Kubernetes

Run `make test-kube` for offline checks. Follow the [local guide](../../docs/kubernetes-local.md) for the disposable Apple Silicon lab. The live run requires a clean checkout and matching current images.

## 本地开发集群

[操作手册](../../docs/kubernetes-workloads.md)说明工作区归属与清理。workload_config 负责渲染和绑定，workloads 负责生命周期，workload_client 在客户端 Pod 内执行。工作负载入口只用于本地。

## 滚动更新与回滚

reliability 管理临时资源和版本切换，rollout_client 在客户端采样，reliability_record 独立复核时序和恢复范围。见[手册](../../docs/kubernetes-reliability.md)。

## Kubernetes 综合验收

kube_platform 管理一次集群生命周期，cluster_addons 准备固定组件，platform_network 核对准入和路由，autoscale 观察伸缩，platform_record 离线复核。参见[操作手册](../../docs/kubernetes-platform.md)。
