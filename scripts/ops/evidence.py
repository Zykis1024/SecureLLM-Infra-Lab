"""Standard-library data-only report verifier. Run from a trusted checkout with -I."""

import argparse
import hashlib
import json
import math
import os
import re
import runpy
import stat
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OLD = ROOT / "experiments/phase-4.4"
REPO = "Zykis1024/SecureLLM-Infra-Lab"
NAMES = {
    "summary.md",
    "python.json",
    "cache.json",
    "images.json",
    "integration.json",
    "evaluation.json",
    "timings.json",
}
MIB = 1024**2
FIELDS = ("run", "attempt", "checkout", "tree")
ROLES = {"fast", "default", "enhanced"}
PLANS = {
    "fast": "doctor-platform doctor-ci lock deps lint format-check compile "
    "shell makefile suite-fast",
    "default": "doctor-ci suite-default",
    "enhanced": "doctor-python suite-enhanced dataset reproduce paired",
}


def need(ok, hint="Invalid evidence"):
    if not ok:
        raise ValueError(hint)


def unique(items):
    out = {}
    for k, v in items:
        need(k not in out, "Duplicate field")
        out[k] = v
    return out


def finite(value):
    if isinstance(value, dict):
        for v in value.values():
            finite(v)
    elif isinstance(value, list):
        for v in value:
            finite(v)
    elif isinstance(value, float):
        need(math.isfinite(value) and value >= 0, "Invalid timing")
    elif type(value) is int:
        need(value >= 0, "Negative number")


def parse(raw):
    result = json.loads(raw, object_pairs_hook=unique)
    finite(result)
    return result


def encode(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def hexid(x, n=64):
    need(type(x) is str and re.fullmatch(rf"[a-f0-9]{{{n}}}", x), "Invalid digest")


def numeric(t):
    return type(t) in (int, float) and math.isfinite(t) and t >= 0


def fields(obj, keys):
    need(isinstance(obj, dict) and set(obj) == set(keys.split()), "Unexpected field set")


def shape(now, ref):
    """Freeze the observed field set, including nested jobs, without copying raw logs."""
    if isinstance(ref, dict):
        need(isinstance(now, dict) and now.keys() == ref.keys(), "Unapproved field")
        for k, r in ref.items():
            shape(now[k], r)
    elif isinstance(ref, list):
        need(isinstance(now, list) and len(now) == len(ref), "Unexpected list")
        for v, r in zip(now, ref, strict=True):
            shape(v, r)
    elif numeric(ref):
        need(numeric(now))
    elif type(ref) is str:
        need(type(now) is str and len(now) <= 160 and re.fullmatch(r"[\w./:@+-]+", now))
    else:
        need(type(now) is type(ref))


def identity(env):
    obj = dict(
        repo=env["GITHUB_REPOSITORY"],
        repository_id=env["GITHUB_REPOSITORY_ID"],
        event=env["GITHUB_EVENT_NAME"],
        workflow=env["GITHUB_WORKFLOW"],
        run=env["GITHUB_RUN_ID"],
        attempt=env["GITHUB_RUN_ATTEMPT"],
        checkout=env["GITHUB_SHA"],
    )
    if obj["event"] == "pull_request":
        obj["pr"] = dict(number=env["PR_NUMBER"], head=env["PR_HEAD"], base=env["PR_BASE"])
    return obj


def check_id(i):
    keys = "repo repository_id workflow event run attempt checkout tree"
    fields(i, keys + (" pr" if i["event"] == "pull_request" else ""))
    need(i["workflow"] == "CI" and i["repo"] == REPO and i["repository_id"] == "1493451478")
    need(i["event"] in ("pull_request", "push", "workflow_dispatch"))
    for k in ("run", "attempt"):
        need(re.fullmatch("[1-9][0-9]*", i[k]))
    for k in ("checkout", "tree"):
        hexid(i[k], 40)
    if "pr" in i:
        fields(i["pr"], "head base number")
        need(re.fullmatch("[1-9][0-9]*", i["pr"]["number"]))
        for k in ("head", "base"):
            hexid(i["pr"][k], 40)


def python_checks(py, i, lock):
    fields(py, "schema role checkout tree run attempt digest reports")
    need(type(py["schema"]) is int and py["schema"] == 1 and py["role"] == "python")
    need(set(py["reports"]) == ROLES and all(py[k] == i[k] for k in FIELDS))
    hexid(py["digest"])
    for role, r in py["reports"].items():
        fields(
            r, "role checkout tree run attempt digest lock ms counts checks python uv paired"
        )
        need(r["role"] == role and r["lock"] == lock and all(r[k] == i[k] for k in FIELDS))
        need(set(r["checks"]) == set(PLANS[role].split()) and numeric(r["ms"]))
        need(all(numeric(x) for x in r["checks"].values()))
        need(re.fullmatch(r"3\.12\.\d+", r["python"]) and r["uv"] == "0.13.1")
        c = r["counts"]
        fields(
            c,
            "complete collected passed failed skipped errors xfailed xpassed "
            "deselected first_failure deficient_files default_digest suite_digest "
            "nemo_passed files",
        )
        for k in ("default_digest", "suite_digest"):
            hexid(c[k])
        need(
            c["complete"] is True and c["first_failure"] is None and c["deficient_files"] == []
        )
        for k in ("failed", "skipped", "errors", "xfailed", "xpassed", "deselected"):
            need(type(c[k]) is int and c[k] == 0)
        for k in ("collected", "passed", "nemo_passed", "files"):
            need(type(c[k]) is int)
        need(
            c["passed"] == c["collected"] >= c["files"] > 0
            and r["digest"] == c["default_digest"]
        )
        if role != "fast":
            need(c["default_digest"] == py["digest"])
        if role == "enhanced":
            need(
                c["nemo_passed"] >= 18
                and encode(r["paired"])
                == encode(
                    dict(
                        historical_match=True,
                        sdk="0.25.0",
                        modes=dict(
                            native=dict(samples=60, calls=55, sdk_events=0),
                            hybrid=dict(samples=60, calls=50, sdk_events=100),
                        ),
                    )
                )
            )
        else:
            need(c["nemo_passed"] == 0 and r["paired"] is None)
    counts = {k: v["counts"] for k, v in py["reports"].items()}
    need(
        counts["enhanced"]["passed"]
        == counts["default"]["passed"] + counts["enhanced"]["nemo_passed"]
    )
    need(counts["fast"]["passed"] <= counts["default"]["passed"])


def cache_checks(c, i):
    fields(c, "zone wheel layer uv buildkit setup_ms save")
    zone = c["zone"]
    allowed = {"off"}
    if i["event"] == "push":
        allowed.add("main")
    if "pr" in i:
        allowed.add("trial-" + i["pr"]["number"])
    need(zone in allowed and numeric(c["setup_ms"]))
    for k, role in [("wheel", "wheel"), ("layer", "native")]:
        need(re.fullmatch("sl45-v1-" + zone + "-" + role + "-[a-f0-9]{64}", c[k]))
    if zone == "off":
        need(c["uv"] is c["buildkit"] is None and c["save"] == "disabled")
        return
    need(c["save"] == "observe-after-upload")
    for kind in ("uv", "buildkit"):
        row = c[kind]
        extra = " ms" if kind == "uv" else " setup_ms removed"
        if kind == "buildkit" and row["restore"] == "miss":
            extra += " export_ms"
        fields(row, "restore consumed bytes" + extra)
        need(row["restore"] in ("exact", "miss") and type(row["consumed"]) is bool)
        need(
            type(row["bytes"]) is int
            and 0 < row["bytes"] <= (64 if kind == "uv" else 256) * MIB
        )
        need(not row["consumed"] or row["restore"] == "exact")
        need(all(numeric(t) for n, t in row.items() if n.endswith("ms")))
        if kind == "buildkit":
            need(row["removed"] is True)
        else:
            need(row["consumed"] is (row["restore"] == "exact"))


def contents(i, docs):
    check_id(i)
    images = docs["images"]
    fields(images, "rows host sources config bases")
    rows = images["rows"]
    projects = {**docs["integration"], "volume": docs["evaluation"]}
    need(set(docs["integration"]) == {"native", "hybrid", "dual"})
    ref = parse((OLD / "linux.json").read_bytes())["integration"]["details"]
    shape(projects, ref["projects"])
    shape(images["sources"], ref["sources"])
    shape(images["host"], ref["host"])
    need(images["bases"] == ref["bases"])
    # Only the previously reviewed image metadata is transportable.
    shape(rows, ref["rows"])
    hexid(rows[0]["lock"])
    for row in rows:
        need(row["lock"] == rows[0]["lock"] and row["step"] == "done")
        need(all(re.fullmatch("sha256:[a-f0-9]{64}", v) for v in row["layers"]))
    times = docs["timings"]
    fields(times, "integration_ms")
    need(numeric(times["integration_ms"]))
    # Trusted validator is read from this checkout, never from a received archive.
    prior = runpy.run_path(str(OLD / "verify.py"))
    details = dict(**images, projects=projects, identity=i, step="complete")
    prior["verify_run"](
        dict(details=details, code=0, status="PASS", duration_ms=times["integration_ms"]),
        "linux/amd64",
        i["checkout"],
        i["tree"],
    )
    python_checks(docs["python"], i, rows[0]["lock"])
    cache_checks(docs["cache"], i)
    return dict(
        lock=rows[0]["lock"],
        config=images["config"],
        evidence=digest(encode(projects)),
        python_digest=docs["python"]["digest"],
        python_record=digest(encode(docs["python"])),
        images=[r["image_id"] for r in rows[3:]],
    )


def summary(i, docs):
    py = docs["python"]["reports"]
    cache = docs["cache"]
    lines = [
        "# CI execution evidence",
        "",
        f"Checkout {i['checkout']} on linux/amd64",
        f"https://github.com/{REPO}/actions/runs/{i['run']}/attempts/{i['attempt']}",
        "Python, builds and runtime passed. Transport and final gate are checked separately.",
        "",
        "|Role|Passed|ms|",
        "|---|---:|---:|",
    ]
    for k in sorted(py):
        lines.append(f"|{k}|{py[k]['counts']['passed']}|{py[k]['ms']}|")
    lines += ["", f"Cache scope {cache['zone']}. Locked setup {cache['setup_ms']} ms."]
    for key in ("uv", "buildkit"):
        if cache[key]:
            r = cache[key]
            lines.append(
                f"- {key} {r['restore']}, consumed {r['consumed']}, {r['bytes']} bytes"
            )
    lines += [
        "",
        f"Integration {docs['timings']['integration_ms']} ms, two rounds, round two selected.",
        "Three gateway profiles, 92 case positions per path, 80 audit groups per route.",
        "Offline replay and scoped cleanup passed. Mock inputs only. No image published.",
        "Check cache steps. Verify with scripts/ops/evidence.py from a trusted checkout.",
    ]
    return ("\n".join(lines) + "\n").encode()


def build(i, docs):
    need(set(docs) == {x[:-5] for x in NAMES if x.endswith(".json")})
    finite(docs)
    contents(i, docs)
    data = {k + ".json": encode(v) for k, v in docs.items()}
    data["summary.md"] = summary(i, docs)
    entries = {k: dict(bytes=len(v), sha256=digest(v)) for k, v in data.items()}
    data["manifest.json"] = encode(dict(schema=1, role="execution", identity=i, files=entries))
    return data


def files(path):
    need(not path.is_symlink() and path.absolute() == path.resolve(), "Indirect path")
    expected = NAMES | {"manifest.json"}
    if path.is_dir():
        need({p.name for p in path.iterdir()} == expected, "Unexpected directory entries")
        sizes = {}
        for p in path.iterdir():
            need(
                not p.is_symlink() and p.is_file() and p.stat().st_nlink == 1, "Unexpected link"
            )
            sizes[p.name] = p.stat().st_size
        limits(sizes)
        return {k: (path / k).read_bytes() for k in expected}
    need(path.is_file() and path.stat().st_size <= 6 * MIB, "Invalid archive")
    with zipfile.ZipFile(path) as z:
        items = z.infolist()
        need(
            len(items) == len(expected) and {p.filename for p in items} == expected,
            "Archive set",
        )
        for p in items:
            need(
                p.orig_filename == p.filename
                and stat.S_IFMT(p.external_attr >> 16) in (0, stat.S_IFREG)
                and p.compress_type in (0, 8)
                and not p.flag_bits & 1,
                "Archive type",
            )
        limits({p.filename: p.file_size for p in items})
        return {p.filename: z.read(p) for p in items}


def limits(sizes):
    need(
        sum(sizes.values()) <= 5 * MIB and all(0 < n <= 2 * MIB for n in sizes.values()),
        "Size limit",
    )


def verify(path, expected, *, archive=None, env=None):
    need(__debug__, "Use Python without -O")
    hexid(expected)
    raw = files(path)
    if archive is not None:
        hexid(archive)
        need(path.is_file() and digest(path.read_bytes()) == archive, "Transport digest")
    manifest = raw["manifest.json"]
    need(digest(manifest) == expected, "Manifest digest")
    m = parse(manifest)
    i = m["identity"]
    check_id(i)
    if env is not None:
        need(identity(env) | {"tree": env["EXPECTED_TREE"]} == i, "Wrong event")
    for k in NAMES:
        v = raw[k]
        need(m["files"][k] == dict(bytes=len(v), sha256=digest(v)), "File digest")
    docs = {k[:-5]: parse(raw[k]) for k in NAMES if k.endswith(".json")}
    need(raw == build(i, docs), "Noncanonical evidence")
    return dict(**i, manifest=expected, **contents(i, docs))


def pack(src, dest):
    need(src.is_file() and not src.is_symlink() and src.stat().st_size <= 5 * MIB)
    value = parse(src.read_bytes())
    fields(value, "identity documents")
    return write_bundle(value["identity"], value["documents"], dest)


def write_bundle(i, docs, dest):
    data = build(i, docs)
    limits({k: len(v) for k, v in data.items()})
    need(dest.absolute() == dest.resolve())
    dest.mkdir(mode=0o700)
    for k, v in data.items():
        with (dest / k).open("xb") as f:
            f.write(v)
    return verify(dest, digest(data["manifest.json"]))


def emit(k, v):
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
        print(k + "=" + v, file=out)


def hosted_pack(env, root):
    setup = parse((root / "setup.json").read_bytes())
    obs = parse((root / "observed.json").read_bytes())
    d = obs["details"]
    i = identity(env) | {"tree": d["identity"]["tree"]}
    need(all(i[k] == d["identity"][k] for k in FIELDS) and d["step"] == "complete")
    # Explicitly select report sections. Only the reviewed Phase 4.4 field sets survive.
    images = {k: d[k] for k in ("rows", "bases", "sources", "host", "config")}
    images["rows"][0].pop("external_native", None)
    cache = dict(
        **setup,
        buildkit=d.get("layer_cache"),
        save="disabled" if setup["zone"] == "off" else "observe-after-upload",
    )
    docs = dict(
        python=parse(env["PYTHON_RECEIPT"]),
        cache=cache,
        images=images,
        integration={k: d["projects"][k] for k in ("native", "hybrid", "dual")},
        evaluation=d["projects"]["volume"],
        timings=dict(integration_ms=obs["duration_ms"]),
    )
    result = write_bundle(i, docs, root / "bundle")
    emit("manifest", result["manifest"])
    emit("tree", i["tree"])
    emit("name", f"sl45-v1-{i['run']}-{i['attempt']}")
    emit("days", {"push": "7", "pull_request": "3", "workflow_dispatch": "1"}[i["event"]])
    with Path(env["GITHUB_STEP_SUMMARY"]).open("a") as f:
        print(summary(i, docs).decode(), file=f)
    print("CACHE_RECORD=" + encode(cache).decode())


def hosted_verify(env, root):
    paths = list((root / "download").rglob("*"))
    need(all(not p.is_symlink() for p in paths))
    archives = [p for p in paths if p.is_file()]
    need(len(archives) == 1, "Expected one archive")
    result = verify(archives[0], env["MANIFEST"], archive=env["ARCHIVE"], env=env)
    proof = dict(
        **result,
        schema=1,
        role="verification",
        artifact=env["ARTIFACT_ID"],
        archive=env["ARCHIVE"],
        name=env["ARTIFACT_NAME"],
    )
    emit("receipt", encode(proof).decode())
    print("VERIFIED_RECORD=" + encode(proof).decode())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--expected-manifest-sha256")
    parser.add_argument("--archive-sha256")
    parser.add_argument("--hosted", choices=["pack", "verify"])
    args = parser.parse_args()
    if args.hosted:
        root = Path(os.environ["RUNNER_TEMP"]) / "sl45"
        (hosted_verify if args.hosted == "verify" else hosted_pack)(os.environ, root)
    else:
        need(args.bundle and args.expected_manifest_sha256, "Specify bundle and trusted digest")
        print(
            encode(
                verify(args.bundle, args.expected_manifest_sha256, archive=args.archive_sha256)
            ).decode()
        )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        import traceback

        line = traceback.extract_tb(exc.__traceback__)[-1]
        print(
            "Evidence rejected",
            type(exc).__name__,
            Path(line.filename).name,
            line.lineno,
            file=sys.stderr,
        )
        sys.exit(6)
