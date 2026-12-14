"""Project version contract. Write changes only to an isolated preview directory."""

import ast
import re
import shutil
import sys
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory

from .core import ROOT, execute, require

PROJECT = "securellm-infra-lab"
FACTORY = "app/factory.py"
FILES = ("pyproject.toml", "uv.lock", FACTORY)
NUMBER = r"(0|[1-9][0-9]{0,7})"
TRIPLE = r"\.".join([NUMBER] * 3)


def version(value, *, semver=False):
    suffix = r"-rc\." if semver else "rc"
    m = re.fullmatch(TRIPLE + "(?:" + suffix + r"([1-9][0-9]{0,7}))?", value, re.ASCII)
    require(m, "Only canonical X.Y.Z and numbered RC versions are supported")
    a, b, c, rc = m.groups()
    base = ".".join([a, b, c])
    public = base + (f"-rc.{rc}" if rc else "")
    return dict(
        python=base + (f"rc{rc}" if rc else ""),
        semver=public,
        proposed_git_tag="v" + public,
        order=[int(a), int(b), int(c), int(rc or 100000000)],
    )


def projection(data):
    values = [
        arg.value
        for node in ast.walk(ast.parse(data))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "FastAPI"
        for arg in node.keywords
        if arg.arg == "version"
    ]
    require(
        len(values) == 1 and isinstance(values[0], ast.Constant), "FastAPI version projection"
    )
    return values[0].value


def check(root=ROOT):
    require(
        all((root / k).resolve() == (root / k).absolute() for k in FILES),
        "Indirect version input",
    )
    meta = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    require(meta["name"] == PROJECT, "Incorrect project")
    v = version(meta["version"])
    lock = tomllib.loads((root / "uv.lock").read_text())
    rows = [p for p in lock["package"] if p["name"] == PROJECT]
    require(
        len(rows) == 1
        and rows[0]["source"] == {"virtual": "."}
        and rows[0]["version"] == v["python"],
        "Root lock mismatch",
    )
    require(
        projection((root / FACTORY).read_bytes()) == v["python"], "FastAPI projection differs"
    )
    return v


def predecessor(v):
    base, _, rc = v["python"].partition("rc")
    require(rc != "1", "First RC needs an explicitly verified prior version")
    return version(base + "rc" + str(int(rc) - 1 if rc else 1))


def preview(value, *, expected, root=ROOT, rehearsal=False):
    """Return a three-file projection, never edit the caller's checkout or historical locks."""
    old = check(root)
    new = version(value)
    require(expected == old["python"], "Stale version input")
    require(
        new["order"] > old["order"] or (rehearsal and new == predecessor(old)),
        "Version must advance",
    )
    original = {f: (root / f).read_bytes() for f in FILES}
    with TemporaryDirectory() as directory:
        stage = Path(directory).resolve()
        for f in FILES:
            (stage / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / f, stage / f)
        execute(
            [
                "uv",
                "version",
                value,
                "--frozen",
                "--offline",
                "--directory",
                str(stage),
                "--python",
                sys.executable,
            ],
            timeout=90,
        )
        # uv's frozen operation does not need index metadata. Project the one virtual
        # root, then require uv to accept the result without a resolution or a sync.
        anchor = (
            f'name = "{PROJECT}"\nversion = "{expected}"\nsource = {{ virtual = "." }}'.encode()
        )
        lock = original["uv.lock"]
        require(lock.count(anchor) == 1, "Ambiguous root lock projection")
        updated = anchor.replace(expected.encode(), value.encode())
        (stage / "uv.lock").write_bytes(lock.replace(anchor, updated))
        execute(
            [
                "uv",
                "lock",
                "--check",
                "--offline",
                "--directory",
                str(stage),
                "--python",
                sys.executable,
            ],
            timeout=90,
        )
        before = f'version="{expected}"'.encode()
        require(original[FACTORY].count(before) == 1, "Ambiguous projection")
        (stage / FACTORY).write_bytes(
            original[FACTORY].replace(before, f'version="{value}"'.encode())
        )
        require(check(stage) == new, "Version preview unsuccessful")
        result = {f: (stage / f).read_bytes() for f in FILES}
        for f in FILES:
            left, right = original[f].splitlines(), result[f].splitlines()
            diff = [(x, y) for x, y in zip(left, right, strict=True) if x != y]
            require(
                len(diff) == 1
                and diff[0][0].replace(expected.encode(), value.encode()) == diff[0][1],
                "Unexpected version diff",
            )
            require(original[f] == (root / f).read_bytes(), "Source drift")
        return result
