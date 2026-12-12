# Local operations

From the root, start with `make help` and `make setup-all`. For structured output run `scripts/ops/run.sh status --json`. Select a literal target from tasks.py. The shell wrapper chooses a local interpreter, the CLI executes a plan and core.py bounds subprocesses and protects paths. services.py manages the manual project only. environment.py checks pinned artifacts separately from temporary source builds.

Add a public name to the Makefile, task registry and tests together. Keep the help path independent of Docker. Never print a child process stream directly. See the [runbook](../../docs/operations-runbook.md), [diagnostic codes](../../docs/logging-and-diagnostics.md) and [offline tests](../../tests/test_operations.py).
