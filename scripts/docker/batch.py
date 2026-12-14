"""Offline batch acceptance and historical, per-case comparisons."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import copytree
from time import monotonic

from evaluation.dataset import DEFAULT, sha
from evaluation.reporting import read
from scripts.docker.images import REV
from scripts.docker.runtime import elapsed, sample, state

HISTORY = Path("experiments/phase-2.6")
ENVIRONMENT = {
    "git_commit",
    "git_worktree_dirty",
    "build_inputs_sha256",
    "source_kind",
    "python_version",
    "operating_system",
    "os_version",
    "architecture",
    "dependency_lock_sha256",
}


def compare(path, mode, revision, *, architecture="aarch64", expected_lock=None):
    meta, rows = read(path)
    old, expected = read(HISTORY / mode)
    a, b = meta["conditions"], old["conditions"]
    changes = {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}
    assert changes <= ENVIRONMENT
    assert a["git_commit"] == revision and a["source_kind"] == "image-build"
    assert a["git_worktree_dirty"] is False and a["architecture"] == architecture
    lock = sha(Path("uv.lock")) if expected_lock is None else expected_lock
    assert a["operating_system"] == "Linux" and a["dependency_lock_sha256"] == lock
    assert a["dataset_sha256"] == sha(DEFAULT)
    assert rows == expected and len(rows) == meta["valid_cases"] == 60
    assert all(r["contract_ok"] for r in rows)
    assert sha(path / "metrics.json") == sha(HISTORY / mode / "metrics.json")
    return dict(
        mode=mode,
        valid=len(rows),
        contract=sum(r["contract_ok"] for r in rows),
        correct=sum(r["actual_action"] == r["expected_action"] for r in rows),
        model_calls=sum(r["model_called"] for r in rows),
        nemo_events=sum(
            stage["nemo"] != "NOT_RUN" for r in rows for stage in r["trace"].values()
        ),
        historical_matches=len(rows),
        condition_changes=sorted(changes),
        results_sha256=meta["results_sha256"],
        experiment_id=meta["experiment_id"],
    )


def observe(lab, cid):
    try:
        reading = sample(lab, cid, "batch")
        return reading if reading["pids"] else None
    except (SystemExit, ValueError, AttributeError):
        if state(lab, cid, "{{.State.Status}}") != "exited":
            raise
        return None


def job(lab, image, kind, *args, export=False, restore=False):
    d = lab.docker
    t0 = monotonic()
    options = ["--network=none", "--pull=never", "--cpus", "1", "--memory", "1g"]
    sources = {}
    mounted = lab.profile == "hardened"
    if lab.profile:
        options = lab.policy.options(lab.target, lab.profile)
    if mounted:
        sources, args = lab.storage(kind, args, export, restore)
        for dst, src in sources.items():
            mode = "" if dst == "/results" else ",readonly"
            options.extend(["--mount", f"type=bind,src={src},dst={dst}{mode}"])
    cid = d("create", "--label", lab.label, *options, image, *args)
    if restore and not mounted:
        for name in ("first", "second"):
            d("cp", str(lab.out / name), cid + ":/tmp/" + name)
    d("start", cid)
    start_ms = elapsed(t0)
    if lab.profile and kind == "hybrid":
        lab.verify(cid, args, sources)
    with ThreadPoolExecutor(1) as pool:
        sample_future = pool.submit(observe, lab, cid) if export else None
        code = int(d("wait", cid, timeout=150))
        finish_ms = elapsed(t0)
        stats = sample_future.result() if sample_future else None
    assert state(lab, cid, "{{.State.OOMKilled}} {{len .Mounts}}") == f"false {len(sources)}"
    if code:
        print("Batch failed", kind, code)
        raise SystemExit(code)
    if lab.profile and kind != "hybrid":
        lab.verify(cid, args, sources, process=False)
    if kind == "validate":
        assert sha(DEFAULT) in d("logs", cid)
    if restore:
        assert "Two independent runs agree" in d("logs", cid)
    tick = monotonic()
    if export and mounted:
        folder = Path(sources["/results"]) / "report"
        assert folder.is_dir() and not folder.is_symlink()
        assert all(
            not x.is_symlink() and (x.is_dir() or x.is_file()) for x in folder.rglob("*")
        )
        copytree(folder, lab.out / kind)
    elif export:
        d("cp", cid + ":/tmp/report", str(lab.out / kind))
    export_ms = elapsed(tick) if export else None
    d("rm", cid)
    print("[PASS] offline", kind, finish_ms, "ms", flush=True)
    return dict(
        job=kind,
        start_ms=start_ms,
        finish_ms=finish_ms,
        export_ms=export_ms,
        exit_code=code,
        resource_snapshot=stats,
        oom_killed=False,
    )


def validate(lab, image):
    rev = lab.docker(
        "image", "inspect", "--format", '{{index .Config.Labels "' + REV + '"}}', image
    )
    jobs = [job(lab, image, "validate", "validate")]
    results = {}
    for name in ("native", "hybrid", "first", "second"):
        mode = "both" if name in ("first", "second") else name
        jobs.append(
            job(lab, image, name, "run", "--mode", mode, "--output", "/tmp/report", export=True)
        )
        root = lab.out / name
        if mode == "both":
            results[name] = [compare(root / m, m, rev) for m in ("native", "hybrid")]
            for f in ("summary.json", "comparison.json", "discrepancies.csv"):
                assert sha(root / f) == sha(HISTORY / f)
        else:
            results[name] = [compare(root, mode, rev)]
    jobs.append(
        job(
            lab,
            image,
            "reproduce",
            "reproduce",
            "--first",
            "/tmp/first",
            "--second",
            "/tmp/second",
            restore=True,
        )
    )
    assert len({r[0]["experiment_id"] for r in results.values()}) == 4
    lab.save(
        "evaluation-validation",
        dict(
            image_id=image,
            jobs=jobs,
            source_commit=rev,
            dataset_sha256=sha(DEFAULT),
            reproduced=True,
        ),
    )
    lab.save("evaluation-comparison", dict(results=results, history=str(HISTORY)))
