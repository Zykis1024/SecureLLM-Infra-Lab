"""Controlled BuildKit experiments. Never modify the checkout or the accepted tags."""

import json
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from .images import Build, encoded, require, sha
from .runtime import export


def compare(a, b):
    return {field: a[field] == b[field] for field in a}


def observe(build, folder, name):
    lab = build.lab
    info = lab.inspect(name)
    iid = info["image_id"]
    config = lab.docker("image", "inspect", "--format", "{{json .Config}}", iid)
    result = dict(
        image_id=iid,
        config_fields_sha256=sha(encoded(json.loads(config))),
        layers=info["layers"],
        packages_sha256=sha(encoded(info["runtime"]["packages"])),
        files_sha256=sha(encoded(info["runtime"]["files"])),
        inputs_digest=build.digest,
    )
    previous = lab.out
    try:
        lab.out = folder
        folder.mkdir()
        with lab.resources():
            lab.validate(iid)
        if lab.target == "evaluation":
            runs = json.loads((folder / "evaluation-comparison.json").read_text())["results"]
            stable = [r["results_sha256"] for r in runs["first"]]
        else:
            runs = json.loads((folder / "behavior-parity.json").read_text())["rounds"]
            stable = [r["container"] for r in runs]
        result["behavior_sha256"] = sha(encoded(stable))
    finally:
        lab.out = previous
    return result


def repeat(build, root):
    lab = build.lab
    # Keep both references until both runtime observations have been collected.
    with ExitStack() as stack:
        rows = []
        refs = []
        for i in (1, 2):
            ref = stack.enter_context(build.temporary())
            refs.append(ref)
            rows.append(build.make(root, ref, f"independent-{i}", "--no-cache"))
        a, b = [observe(build, lab.out / f"run-{i}", ref) for i, ref in enumerate(refs, 1)]
        same = compare(a, b)
        lab.save(
            "reproducibility",
            dict(
                target=lab.target,
                builds=rows,
                first=a,
                second=b,
                equal=same,
                manifest_digest_verified=False,
            ),
        )
        print("Comparison", lab.target, same, flush=True)
        require(
            all(
                same[k]
                for k in ("inputs_digest", "files_sha256", "packages_sha256", "behavior_sha256")
            ),
            "reproducibility",
        )


def timings(build, root):
    lab = build.lab
    rows = []
    cache = ("--build-arg", "CACHE_ID=securellm-" + lab.run_id)

    def run(scenario, *args, variant=None):
        with build.temporary() as ref:
            row = build.make(root, ref, scenario, *cache, *args, variant=variant)
            if variant:
                # The only changed bytes are a comment. Still exercise the live API.
                prev = lab.out
                try:
                    lab.out = prev / variant
                    lab.out.mkdir()
                    with lab.resources():
                        lab.validate(row["image_id"])
                finally:
                    lab.out = prev
            rows.append(row)
            export(lab.out / "build-measurements.csv", rows)

    run("fresh-project-cache", "--no-cache")
    for i in range(3):
        run(f"same-{i + 1}")
    if lab.target == "native":
        entry = root / "app/main.py"
        original = entry.read_bytes()
        for i in range(3):
            case = f"comment-{lab.run_id}-{i + 1}"
            entry.write_bytes(original + b"\n# " + case.encode() + b"\n")
            run(f"incremental-{i + 1}", variant=case)
        entry.write_bytes(original)
        # Keep the mount available. Distinct equivalent boolean spellings force
        # a new RUN cache key without disabling the package cache for the stage.
        run("prime-mount", "--build-arg", "UV_OFFLINE=0")
        require(rows[-1]["uv_step"] == "executed", "mount priming skipped")
        for i, offline in enumerate(("true", "1"), 1):
            run(
                f"offline-sync-{i}",
                "--network=none",
                "--build-arg",
                f"UV_OFFLINE={offline}",
            )
            require(rows[-1]["uv_step"] == "executed", "offline sync skipped")
    lab.save(
        "cache-observations",
        dict(
            target=lab.target,
            cache_id=cache[1],
            base_preloaded=True,
            layer_cache_disabled_for_first=True,
            measurements=rows,
        ),
    )


def measure(lab, action):
    build = Build(lab)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        build.stage(root)
        if action == "benchmark":
            timings(build, root)
        else:
            repeat(build, root)
        build.verify_source()
