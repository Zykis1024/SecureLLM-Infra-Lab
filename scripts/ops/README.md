# Local operations

From the root, start with `make help` and `make setup-all`. For structured output run `scripts/ops/run.sh status --json`. Select a literal target from tasks.py. The shell wrapper chooses a local interpreter, the CLI executes a plan and core.py bounds subprocesses and protects paths. services.py manages the manual project only. environment.py checks pinned artifacts separately from temporary source builds.

Add a public name to the Makefile, task registry and tests together. Keep the help path independent of Docker. Never print a child process stream directly. See the [runbook](../../docs/operations-runbook.md), [diagnostic codes](../../docs/logging-and-diagnostics.md) and [offline tests](../../tests/test_operations.py).

## 3.7 发布记录

release.py 对照 HEAD、文件、引擎 ID 和标签。先 make build-current，随后 make verify-current 或 make verify-final。失败时检查步骤 code 和 cleanup，勿仅依赖外层 make 的退出值。[运行说明](../../docs/docker-recovery.md)

## 4.1 Portable entry points

Use `make platform` for host facts and `make capabilities` for optional components. Run `make doctor-platform` before setup and `make doctor-ci` after default setup. `make test-platform` covers platform behavior. `make verify-platform` runs both preflights and the platform suite. See [command coverage](../../docs/makefile-platform-support.md).
