"""Bounded local operations with allow-listed terminal and JSON output."""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import traceback
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from uuid import uuid4

from . import environment as env
from . import tasks
from .core import OUT, ROOT, Failure, atomic, cleanup, execute, lock, require, safe


def elapsed(t):
    return round((monotonic() - t) * 1000, 3)


def now():
    return datetime.now(UTC).isoformat()


def tail_value(value):
    require(
        re.fullmatch(r"[1-9][0-9]{0,2}", value) and int(value) <= 200, "TAIL must be 1..200", 2
    )
    return int(value)


def command(name):
    if name == "shell":
        for script in tasks.SCRIPTS:
            execute(["/bin/bash", "-n", script])
        return {"scripts": len(tasks.SCRIPTS)}
    argv = tasks.COMMANDS[name]
    overrides = {}
    if name in ("sync", "sync-nemo"):
        target = ".venv" if name == "sync" else ".venv-nemo"
        overrides["UV_PROJECT_ENVIRONMENT"] = str(safe(Path(target)))
    if name.startswith("test"):
        argv = [*argv, "--tb=short"]
    output = execute(argv, timeout=1200, env=overrides)
    result = {}
    if name.startswith("test"):
        counts = {
            key: int(count)
            for count, key in re.findall(r"(\d+) (passed|failed|skipped|errors?)\b", output)
        }
        require(counts.get("passed"), "Missing test summary", 6)
        result.update(counts)
    if argv[0] == tasks.COMPOSE:
        runs = re.findall(r"^Evidence: artifacts/phase-3\.5/([a-f0-9]{32})$", output, re.M)
        if name != "compose-validate":
            require(len(runs) == 1, "Expected Compose evidence", 6)
            data = json.loads(
                safe(Path("artifacts/phase-3.5") / runs[0] / "observations.json").read_text()
            )
            ps = data["projects"]
            require(
                data["passed"] and ps and all(r["cleanup"] for r in ps),
                "Incomplete verification",
                6,
            )
            result.update(
                evidence=runs[0],
                projects=len(ps),
                cleaned=True,
                http_matches=sum(req["matches"] for r in ps for req in r["requests"]),
                dns=sum(len(r.get("dns", [])) for r in ps),
                reproduced=any(r.get("reproduced") for r in ps),
            )
    if name == "smoke":
        require("Result: PASS" in output, "Smoke result missing", 6)
    return result


def dispatch(name, tail):
    if name == "deepseek-live":
        from . import deepseek_local

        return deepseek_local.run()
    if name == "deepseek-verify":
        from . import deepseek_lab

        return deepseek_lab.run()
    if name in tasks.OBS:
        from . import observability

        return observability.run(name)
    if name in tasks.PLATFORM_LAB:
        from . import kube_platform

        return kube_platform.run(name)
    if name == "kube-reliability":
        from . import reliability

        return reliability.run()
    if name in tasks.WORKLOADS:
        from . import workloads

        return workloads.run(name)
    if name in tasks.KUBE:
        from . import kind_lab

        return kind_lab.run(name)
    if name in {"ci-acceptance", "ci-history"}:
        from . import acceptance

        if name == "ci-history":
            return acceptance.history()
        return acceptance.verify_pair(
            Path(os.environ["CI_ZIP"]), Path(os.environ["DELIVERY_ZIP"]), os.environ
        )
    if name in tasks.DELIVERY:
        from . import delivery

        return delivery.run(name)
    if name in tasks.EVIDENCE:
        from . import cache_ci, evidence

        if name == "ci-cache-plan":
            return cache_ci.plan(os.environ)
        if name == "ci-evidence-verify":
            return evidence.verify(
                Path(os.environ["EVIDENCE_BUNDLE"]), os.environ["EVIDENCE_SHA256"]
            )
        return evidence.pack(
            Path(os.environ["EVIDENCE_INPUT"]), Path(os.environ["EVIDENCE_OUTPUT"])
        )
    if name in tasks.CONTAINER_CI:
        from . import container_ci

        return container_ci.run(name)
    if name in tasks.IMAGE_CI:
        from . import image_ci

        return image_ci.run(name)
    if name in tasks.CI_CHECKS:
        from . import ci_checks

        if name == "paired":
            return ci_checks.paired()
        return ci_checks.suite(name.split("-")[1])
    if name in tasks.PLATFORM:
        from . import platform_info

        return platform_info.inspect(name)
    if name in tasks.COMMANDS or name == "shell":
        return command(name)
    if name in ("clean", "clean-dry-run"):
        return cleanup(name == "clean")
    if name in tasks.SERVICES | tasks.IMAGES:
        ctx, _ = env.docker()
        if name in tasks.CURRENT:
            from .release import operate

            return operate(ctx, name)
        if name in tasks.IMAGES:
            return env.images(ctx, name)
        from .services import dispatch as manage

        return manage(ctx, name, tail)
    return env.doctor("doctor" if name == "doctor-historical" else name)


def check(name, tail):
    start = monotonic()
    record = dict(name=name, status="PASS", code=0)
    try:
        with open(os.devnull, "w") as quiet, redirect_stdout(quiet), redirect_stderr(quiet):
            record["details"] = dispatch(name, tail)
    except Failure as exc:
        record.update(
            code=exc.code, raw_exit=exc.raw, hint=exc.hint, details=getattr(exc, "details", {})
        )
    except subprocess.TimeoutExpired:
        record.update(code=124, hint="Command timed out. Inspect managed state.")
    except (Exception, SystemExit) as exc:
        record.update(
            code=6,
            error=type(exc).__name__,
            location=[
                f"{Path(f.filename).name}:{f.lineno}"
                for f in traceback.extract_tb(exc.__traceback__)[-4:]
            ],
            hint="Check setup-all, doctor and managed resource ownership.",
        )
    record["duration_ms"] = elapsed(start)
    if record["code"]:
        record["status"] = "UNAVAILABLE" if record["code"] == 3 else "FAIL"
    return record


def run(op, as_json=False):
    require(
        ROOT == Path.cwd() and (ROOT / "compose.yaml").is_file(), "Run from repository root", 2
    )
    require(__debug__, "Optimized Python is unsupported", 2)
    tail = tail_value(os.environ.get("TAIL") or "50") if op == "logs" else 50
    started = monotonic()
    checks = []
    phase = "3.7"
    if op in tasks.PLATFORM | {"verify-platform", "test-platform"}:
        phase = "4.1"
    if op in tasks.CI_PLANS or op == "test-ci":
        phase = "4.2"
    if op in tasks.IMAGE_CI or op == "test-docker-ci":
        phase = "4.3"
    if op in tasks.CONTAINER_CI or op == "test-container-ci":
        phase = "4.4"
    if op in tasks.DELIVERY or op == "test-delivery":
        phase = "4.6"
    if op in {"ci-history", "ci-acceptance", "test-acceptance"}:
        phase = "4.7"
    if op in tasks.KUBE or op == "test-kube":
        phase = "5.1"
    if op in tasks.WORKLOADS or op == "test-workloads":
        phase = "5.2"
    if op in {"kube-reliability", "test-reliability"}:
        phase = "5.3"
    if op in tasks.PLATFORM_LAB or op == "test-kube-platform":
        phase = "5.7"
    if op in tasks.DEEPSEEK or op == "test-deepseek":
        phase = "7"
    if op in {"deepseek-key", "deepseek-serve"}:
        from . import deepseek_local

        require(not as_json, "Use a private terminal")
        if op == "deepseek-serve":
            deepseek_local.serve()
        else:
            deepseek_local.install()
        return 0
    if op in tasks.OBS or op == "test-observability":
        phase = "6"
    data = dict(
        schema_version=1,
        phase=phase,
        operation=op,
        run_id=uuid4().hex,
        started_at=now(),
        checks=checks,
    )
    if op.startswith("verify") or op in tasks.CI_PLANS:
        data.update(
            source_tree=execute(["git", "rev-parse", "HEAD^{tree}"]),
            source_commit=execute(["git", "rev-parse", "HEAD"]),
            working_tree_clean=not execute(["git", "status", "--porcelain"]),
        )
    exclusive = (
        op
        in tasks.DEEPSEEK
        | tasks.OBS
        | tasks.PLATFORM_LAB
        | tasks.WORKLOADS
        | tasks.KUBE
        | tasks.SERVICES
        | tasks.CURRENT
        | {
            "kube-reliability",
            "delivery-rehearsal",
            "rollback-rehearsal",
            "verify-current",
            "verify-final",
            "verify-reproducibility",
        }
        or op
        in (
            "clean",
            "setup",
            "setup-nemo",
            "setup-all",
            "format",
        )
    )
    with lock() if exclusive else nullcontext():
        for name in tasks.PLANS.get(op, [op]):
            if not as_json:
                print("[RUN]", name, flush=True)
            if name in {"runtime-current", "compose-current", "rebuild-current"} and any(
                c["name"] == "doctor-current" and c["code"] for c in checks
            ):
                row = dict(name=name, status="SKIP", code=0, hint="Current release unavailable")
            elif name in ("deps", "deps-nemo") and any(
                c["name"] == ("sync" if name == "deps" else "sync-nemo") and c["code"]
                for c in checks
            ):
                row = dict(name=name, status="SKIP", code=0, hint="Sync failed")
            else:
                row = check(name, tail)
            if op in tasks.CI_PLANS and (row["status"] != "PASS" or row["code"]):
                row["code"] = row["code"] or 6
            checks.append(row)
            if not as_json:
                print(json.dumps(row, ensure_ascii=False), flush=True)
    if op == "ci-full" and all(not row["code"] for row in checks):
        suites = {row["name"]: row["details"] for row in checks}
        if (
            suites["suite-default"]["default_digest"]
            != suites["suite-enhanced"]["default_digest"]
        ):
            checks.append(dict(name="collection-parity", status="FAIL", code=6))
    code = next((r["code"] for r in checks if r["code"]), 0)
    data.update(
        status="FAIL" if code else "PASS",
        code=code,
        finished_at=now(),
        duration_ms=elapsed(started),
        summary={
            s: sum(r["status"] == s for r in checks)
            for s in ("PASS", "FAIL", "SKIP", "UNAVAILABLE")
        },
    )
    if op.startswith("verify") or op in tasks.CI_PLANS:
        folder = (
            Path("artifacts/phase-3.7")
            if op
            in {"verify-current", "verify-reproducibility", "verify-final", "verify-historical"}
            else OUT
        )
        if op == "verify-platform":
            folder = Path("artifacts/phase-4.1")
            data["platform"] = checks[0].get("details", {}).get("host")
        if op in tasks.CI_PLANS:
            folder = Path("artifacts/phase-4.2")
        dest = folder / data["run_id"] / "summary.json"
        try:
            atomic(dest, data)
        except (OSError, Failure):
            if op not in tasks.CI_PLANS:
                raise
            print(json.dumps(dict(status="FAIL", code=code or 7, evidence="unwritable")))
            return code or 7
        if not as_json:
            print("Evidence", dest)
    if as_json:
        print(json.dumps(data))
    else:
        print(data["status"], op, data["summary"], data["duration_ms"], "ms")
    return code


def interrupt(*_):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=sorted(tasks.PUBLIC))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, interrupt)
    try:
        return run(args.operation, args.json)
    except KeyboardInterrupt:
        code, hint = 130, "Interrupted. Check make status."
    except Failure as exc:
        code, hint = exc.code, exc.hint
    except OSError:
        code, hint = 1, "Local operation failed. Check file permissions."
    print(json.dumps(dict(status="FAIL", code=code, hint=hint)))
    return code


if __name__ == "__main__":
    sys.exit(main())
