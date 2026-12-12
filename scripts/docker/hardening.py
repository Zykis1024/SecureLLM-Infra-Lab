"""Local profile acceptance. Use scripts/docker/runtime.sh for the context preflight."""

import csv
import json
import signal
import statistics
import subprocess
import sys
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from . import batch, parity, runtime, runtime_inspection
from .images import TARGETS, encoded, git, require, sha, tag
from .native import Local, interrupt
from .runtime_policy import load

ROOT = Path("artifacts/phase-3.4")
HISTORY = Path("experiments/phase-3.3")
ACTIONS = ("validate", "inspect", "test", "compare", "inventory")


def read(path):
    return json.loads(path.read_text())


class Run(Local):
    def __init__(self, ctx, target, profile):
        super().__init__(ctx, target)
        self.policy, self.policy_digest = load()
        self.profile = profile
        self.stop_seconds = self.policy.select(target, profile)[1].stop_seconds
        self.out = ROOT / self.run_id
        self.label = "lab.securellm.phase34=" + self.run_id
        self.observations = []

    def storage(self, kind, args, export, restore):
        paths = {}
        if export:
            require(
                kind in ("native", "hybrid", "first", "second") and not restore, "batch name"
            )
            folder = self.stage / kind
            folder.mkdir(mode=0o700)
            paths["/results"] = folder
            args = tuple("/results/report" if a == "/tmp/report" else a for a in args)
        elif restore:
            for name in ("first", "second"):
                paths["/" + name] = self.out / name
            args = tuple(
                a.removeprefix("/tmp") if a in ("/tmp/first", "/tmp/second") else a
                for a in args
            )
        for folder in paths.values():
            require(
                folder.is_dir()
                and folder.absolute() == folder.resolve()
                and folder.resolve().is_relative_to(self.out.resolve())
                and "," not in str(folder.resolve()),
                "output directory",
            )
        return {k: str(v.resolve()) for k, v in paths.items()}, args

    verify = runtime_inspection.verify

    def execute(self, action):
        require(ROOT.resolve() == ROOT.absolute(), "indirect artifacts")
        self.out.mkdir(mode=0o700, parents=True)
        revision = git("rev-parse", "HEAD")
        clean = not git("status", "--porcelain")
        history = read(HISTORY / "build-manifest.json")[self.target]
        print(self.target, self.profile, "Evidence:", self.out, flush=True)
        with TemporaryDirectory(dir=self.out) as folder, self.resources():
            self.stage = Path(folder)
            info = self.inspect(history["versioned_reference"])
            self.image = info["image_id"]
            require(
                self.image == history["image_id"]
                and info["source_commit"] == history["source_commit"],
                "image baseline",
            )
            if action == "inventory":
                from .inventory import collect

                collect(self, info, history)
            elif action == "inspect":
                self.probe()
            else:
                self.validate(self.image)
        require(
            not self.stage.exists()
            and self.policy_digest == load()[1]
            and git("rev-parse", "HEAD") == revision,
            "run drift",
        )
        if action in ("test", "compare") and self.target == "evaluation":
            self.verify_results()
        self.save(
            "provenance",
            dict(
                run_id=self.run_id,
                target=self.target,
                profile=self.profile,
                action=action,
                image_id=self.image,
                image_reference=tag(self.target, info["source_commit"]),
                image_source_commit=info["source_commit"],
                runtime_tools_commit=revision,
                clean=clean and not git("status", "--porcelain"),
                runtime_policy_sha256=self.policy_digest,
                resources_cleaned=True,
            ),
        )

    def verify_results(self):
        results = read(self.out / "evaluation-comparison.json")["results"]
        old = read(HISTORY / "evaluation-comparison.json")["results"]
        for key, rows in results.items():
            require(
                [r["results_sha256"] for r in rows] == [r["results_sha256"] for r in old[key]],
                "historical results",
            )
            directory = self.out / key
            sample = batch.HISTORY if key in ("first", "second") else batch.HISTORY / key
            actual = {
                str(f.relative_to(directory)) for f in directory.rglob("*") if f.is_file()
            }
            expected = {
                str(f.relative_to(sample))
                for f in sample.rglob("*")
                if f.is_file() and f.relative_to(sample).parts[0] not in ("repeat", "README.md")
            }
            if key in ("native", "hybrid"):
                # A standalone run also owns the two run-level report files.
                expected.update(("report.md", "summary.json"))
            require(actual == expected, "export file set")

    def probe(self):
        if self.target == "evaluation":
            batch.job(
                self,
                self.image,
                "hybrid",
                "run",
                "--mode",
                "hybrid",
                "--output",
                "/tmp/report",
                export=True,
            )
            batch.compare(
                self.out / "hybrid",
                "hybrid",
                read(self.out / "image-inspection.json")["source_commit"],
            )
        else:
            keys = parity.identities()
            cid = runtime.create(self, self.image, keys.settings())
            _, port, _ = runtime.start(self, cid, monotonic())
            runtime.stop(self, cid, port, parity.Suite(keys, mode=self.target))
            self.docker("rm", cid)


def stable(lab):
    if lab.target == "evaluation":
        results = read(lab.out / "evaluation-comparison.json")["results"]
        return [
            {row["mode"]: row["results_sha256"] for row in results[key]}
            for key in ("first", "second")
        ]
    rounds = read(lab.out / "behavior-parity.json")["rounds"]
    require(all(r["host"] == r["container"] for r in rounds), "host parity")
    return [r["container"] for r in rounds]


def summary(values):
    return dict(
        count=len(values),
        minimum=min(values),
        median=statistics.median(values),
        maximum=max(values),
    )


def measurements(lab):
    if lab.target == "evaluation":
        jobs = read(lab.out / "evaluation-validation.json")["jobs"]
        return {
            key: summary([j[key] for j in jobs if j["job"] in ("first", "second")])
            for key in ("start_ms", "finish_ms", "export_ms")
        }
    with (lab.out / "startup-measurements.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    require(len(rows) == 3 and all(row["status"] == "PASS" for row in rows), "startup rows")
    return {
        key: summary([float(row[key]) for row in rows])
        for key in rows[0]
        if key.endswith("_ms")
    }


def compare_profiles(a, b):
    first, second = stable(a), stable(b)
    require(
        a.image == b.image
        and a.policy_digest == b.policy_digest
        and len(first) == len(second) == 2
        and first == second,
        "profile parity",
    )
    left, right = measurements(a), measurements(b)
    metrics = {}
    for key, lhs in left.items():
        rhs = right[key]
        delta = rhs["median"] - lhs["median"]
        metrics[key] = dict(
            baseline=lhs,
            hardened=rhs,
            delta_ms=round(delta, 4),
            change_percent=round(100 * delta / lhs["median"], 3) if lhs["median"] else None,
        )
    result = dict(
        metrics=metrics,
        target=a.target,
        baseline=a.run_id,
        hardened=b.run_id,
        image_id=a.image,
        rounds=[sha(encoded(row)) for row in first],
    )
    b.save("profile-comparison", result)
    print("[PASS] profile parity", a.target, flush=True)


def main(ctx, action, target):
    if (
        not __debug__
        or ctx not in ("desktop-linux", "default")
        or action not in ACTIONS
        or target not in (*TARGETS, "all")
    ):
        raise SystemExit(2)
    if action == "validate":
        _, digest = load()
        print("Policy validated", digest)
        return
    for name in TARGETS if target == "all" else (target,):
        hard = Run(ctx, name, "hardened")
        if action == "compare":
            before = Run(ctx, name, "baseline")
            before.execute(action)
            hard.execute(action)
            compare_profiles(before, hard)
        else:
            hard.execute(action)


if __name__ == "__main__":
    signal.signal(signal.SIGINT, interrupt)
    signal.signal(signal.SIGTERM, interrupt)
    try:
        main(*sys.argv[1:])
    except subprocess.TimeoutExpired:
        raise SystemExit(124) from None
    except Exception as error:
        for frame in traceback.extract_tb(error.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        print("[FAIL]", type(error).__name__, file=sys.stderr)
        raise SystemExit(1) from None
