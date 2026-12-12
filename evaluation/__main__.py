"""Offline experiment A. CLI invocations own one process and a fresh output folder."""

import argparse
import asyncio
import json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from uuid import uuid4

from app.security.nemo import MARKERS, EngineError, read_markers
from app.security.policy_loader import DEFAULT_PATH, load_security_policy
from evaluation.dataset import ANNOTATION, DEFAULT, MODES, ROOT, load, sha
from evaluation.reporting import observations, paired, read, render, write
from evaluation.runner import run
from evaluation.source import image_source


def now() -> str:
    return datetime.now(UTC).isoformat()


def git(*args) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
    ).strip()


def conditions(dataset: Path) -> dict:
    try:
        sdk = version("nemoguardrails")
    except PackageNotFoundError:
        sdk = None
    return dict(
        dataset_version="1.0.0",
        dataset_sha256=sha(dataset),
        policy_version=load_security_policy().policy_version,
        policy_sha256=sha(DEFAULT_PATH),
        nemo_config_version=read_markers(MARKERS).version,
        nemo_config_sha256=sha(MARKERS),
        **(
            image_source()
            if ROOT == Path("/app") and not (ROOT / ".git").exists()
            else dict(
                git_commit=git("rev-parse", "HEAD"),
                git_worktree_dirty=bool(git("status", "--porcelain")),
            )
        ),
        python_version=platform.python_version(),
        operating_system=platform.system(),
        os_version=platform.mac_ver()[0] or platform.release(),
        architecture=platform.machine(),
        dependency_lock_sha256=sha(ROOT / "uv.lock"),
        nemo_version=sdk,
        annotation_method=ANNOTATION,
        model_backend="MockModel + fixed replies",
        execution_method="sequential HTTPX ASGI",
        timeout_seconds=2,
        quota_per_minute=120,
        random_seed=None,
    )


def execute(args) -> int:
    cases = load(args.dataset)
    if args.command == "validate":
        print(f"{len(cases)} validated · SHA-256 {sha(args.dataset)}")
        return 0
    config = conditions(args.dataset)
    modes = MODES if args.mode == "both" else (args.mode,)
    if "hybrid" in modes and not config["nemo_version"]:
        raise EngineError("missing SDK")
    root = args.output
    root.mkdir(parents=True, exist_ok=False)
    meta = dict(
        experiment_id=uuid4().hex,
        experiment_name="Experiment A",
        experiment_version="1.0.0",
        schema_version=1,
        conditions=config,
        planned_cases=len(cases),
        execution_order=[c.case_id for c in cases],
    )
    start = now()
    for mode in modes:
        folder = root / mode if len(modes) > 1 else root
        folder.mkdir(exist_ok=True)
        begin = now()
        rows = asyncio.run(run(cases, mode))
        path = folder / "results.jsonl"
        observations(path, rows)
        valid = sum(r["status"] == "SUCCESS" for r in rows)
        write(
            folder / "manifest.json",
            meta
            | dict(
                mode=mode,
                started_at=begin,
                completed_at=now(),
                valid_cases=valid,
                invalid_cases=len(rows) - valid,
                results_sha256=sha(path),
            ),
        )
        print(f"{mode} · valid {valid}/{len(cases)}")
    if len(modes) > 1:
        write(
            root / "manifest.json",
            meta
            | dict(
                mode="both",
                started_at=start,
                completed_at=now(),
                runs={m: read(root / m)[0]["valid_cases"] for m in modes},
            ),
        )
    return render(root)


def reproduce(first: Path, second: Path) -> int:
    if first.resolve() == second.resolve():
        raise ValueError
    for root in (first, second):
        paired(root / "native", root / "hybrid")
    for mode in MODES:
        a, x = read(first / mode)
        b, y = read(second / mode)
        if a["experiment_id"] == b["experiment_id"] or a["conditions"] != b["conditions"]:
            raise ValueError
        if (
            x != y
            or a["valid_cases"] != a["planned_cases"]
            or not all(r["contract_ok"] for r in x)
        ):
            return 5
    for name in ("summary.json", "comparison.json", "discrepancies.csv"):
        if sha(first / name) != sha(second / name):
            return 5
    print("Two independent runs agree · all observations, scores and discrepancies")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Experiment A · synthetic decision evaluation")
    commands = parser.add_subparsers(dest="command", required=True)
    for verb in ("validate", "run"):
        p = commands.add_parser(verb)
        p.add_argument("--dataset", type=Path, default=DEFAULT)
        if verb == "run":
            p.add_argument("--mode", choices=(*MODES, "both"), required=True)
            p.add_argument("--output", type=Path, required=True, help="new directory only")
    p = commands.add_parser("compare")
    for m in MODES:
        p.add_argument("--" + m, required=True, type=Path)
    commands.add_parser("report").add_argument(
        "--input", required=True, type=Path, help="regenerate derived files in place"
    )
    p = commands.add_parser("reproduce")
    for arg in ("first", "second"):
        p.add_argument("--" + arg, required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "compare":
            pair = paired(args.native, args.hybrid)
            print(json.dumps({k: pair[k] for k in ("counts", "delta_pp", "net")}))
            return 4 if pair["counts"]["invalid"] else 0
        if args.command == "report":
            return render(args.input)
        if args.command == "reproduce":
            return reproduce(args.first, args.second)
        return execute(args)
    except FileExistsError:
        print("Output exists. Choose a new directory.", file=sys.stderr)
        return 2
    except (EngineError, ImportError, subprocess.SubprocessError):
        print(
            "Check the Git checkout, SDK installation and engine configuration.",
            file=sys.stderr,
        )
        return 3
    except (KeyError, TypeError, ValueError, OSError):
        print("Invalid input, incompatible runs or inaccessible path.", file=sys.stderr)
        return 2
    except Exception:
        print("Unexpected evaluation error.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
