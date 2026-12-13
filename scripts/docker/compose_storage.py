"""Compose batch jobs and read-only evidence export. No access to the host filesystem."""

import json
from pathlib import Path

from . import batch
from . import compose_config as cfg
from .images import require, sha

EXPORT = """
import json,sys,os
from pathlib import Path
p=Path(sys.argv[1])
assert os.geteuid()==65532 and os.getegid()==65532
assert os.statvfs('/var/tmp').f_flag & os.ST_RDONLY
assert p.is_dir() and not p.is_symlink() and p.stat().st_uid==65532
files={}
for f in sorted(p.rglob('*')):
    assert not f.is_symlink() and (f.is_file() or f.is_dir())
    if f.is_file():
        files[str(f.relative_to(p))]=f.read_bytes().decode()
print(json.dumps(files))
"""


def export(project, folder, dest=None):
    payload = project.job(cfg.READER, ["-c", EXPORT, folder], helper=True)
    files = json.loads(payload)
    require(
        files and all(not Path(f).is_absolute() and ".." not in Path(f).parts for f in files),
        "export paths",
    )
    if dest:
        dest.mkdir()
        for name, content in files.items():
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode())
            require(sha(path.read_bytes()) == sha(content.encode()), "export drift")
    return {name: sha(data.encode()) for name, data in files.items()}


def evaluate(project, out, *, architecture="aarch64"):
    revision = cfg.selected()["evaluation"]["source_commit"]
    history = json.loads(Path("experiments/phase-3.4/evaluation-comparison.json").read_text())[
        "hardened"
    ]["results"]
    report = project.report
    base = "/var/tmp/" + project.run_id
    results = {}
    hashes = {}
    report.update(results=results, manifest=hashes, volume=project.volume)
    require(batch.sha(batch.DEFAULT) in project.job(cfg.WRITER, ["validate"]), "dataset")
    for name in ("native", "hybrid", "first", "second"):
        mode = "both" if name in ("first", "second") else name
        folder = base + "/" + name
        project.job(cfg.WRITER, ["run", "--mode", mode, "--output", folder])
        root = out / name
        hashes[name] = export(project, folder, root)
        modes = cfg.TARGETS if mode == "both" else (mode,)
        results[name] = [
            batch.compare(
                root / m if mode == "both" else root, m, revision, architecture=architecture
            )
            for m in modes
        ]
        require(
            [x["results_sha256"] for x in results[name]]
            == [x["results_sha256"] for x in history[name]],
            "historical result",
        )
        sample = batch.HISTORY if mode == "both" else batch.HISTORY / mode
        expected = {
            str(f.relative_to(sample))
            for f in sample.rglob("*")
            if f.is_file() and f.relative_to(sample).parts[0] not in ("repeat", "README.md")
        }
        if mode != "both":
            expected.update(("summary.json", "report.md"))
        else:
            for f in ("summary.json", "comparison.json", "discrepancies.csv"):
                require(hashes[name][f] == batch.sha(batch.HISTORY / f), "paired metrics")
        require(expected == set(hashes[name]), "file set")
        if name == "first":
            project.down()
            require(project.ids("volume") == {project.volume}, "down removed volume")
            require(export(project, folder) == hashes[name], "persistence across down")
            report["retained_after_down"] = True
    require(len({rows[0]["experiment_id"] for rows in results.values()}) == 4, "result reuse")
    require(
        "Two independent runs agree"
        in project.job(
            cfg.READER, ["reproduce", "--first", base + "/first", "--second", base + "/second"]
        ),
        "reproduction",
    )
    require(export(project, base + "/first") == hashes["first"], "first overwritten")
    report["reproduced"] = True
    report["dataset_sha256"] = batch.sha(batch.DEFAULT)
