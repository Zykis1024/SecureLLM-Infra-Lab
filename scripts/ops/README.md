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
