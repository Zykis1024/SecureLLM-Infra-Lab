"""Print review inputs from the current Python environment and the pinned project lock."""

import argparse
import csv
import hashlib
import io
import re
import subprocess
import sys
import tomllib
import zipfile
from email.parser import BytesParser
from importlib import metadata
from pathlib import Path


def name(s):
    return re.sub(r"[-_.]+", "-", s).lower()


def wheel_metadata(p):
    (wheel,) = p["wheels"]
    if (
        not wheel["url"].startswith("https://files.pythonhosted.org/")
        or wheel["size"] > 1000000
    ):
        raise ValueError("Review wheel source and size")
    data = subprocess.check_output(
        [
            "curl",
            "--disable",
            "--http1.1",
            "--fail",
            "--silent",
            "--show-error",
            "--max-time",
            "30",
            "--max-filesize",
            str(wheel["size"]),
            "--proto",
            "=https",
            wheel["url"],
        ]
    )
    if (
        len(data) != wheel["size"]
        or "sha256:" + hashlib.sha256(data).hexdigest() != wheel["hash"]
    ):
        raise ValueError("Wheel integrity mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        paths = archive.namelist()
        (entry,) = [f for f in paths if f.endswith(".dist-info/METADATA")]
        m = BytesParser().parsebytes(archive.read(entry))
        if name(m["Name"]) != name(p["name"]) or m["Version"] != p["version"]:
            raise ValueError("Wheel metadata mismatch")
        return m, [Path(f) for f in paths]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--include-windows",
        action="store_true",
        help="Read the two pinned Windows-only dependencies from PyPI, without installing them",
    )
    options = parser.parse_args()
    lock = Path("uv.lock").read_bytes()
    meta = tomllib.loads(Path("pyproject.toml").read_text())
    direct = {
        "runtime": meta["project"]["dependencies"],
        **meta["project"]["optional-dependencies"],
        **meta["dependency-groups"],
    }
    scopes = {}
    for group, entries in direct.items():
        for entry in entries:
            scopes.setdefault(name(re.split("[<>=!~; ]", entry)[0]), []).append(group)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "package",
            "locked_version",
            "direct_groups",
            "metadata_field",
            "reported_license",
            "license_files",
            "review",
        ]
    )
    packages = tomllib.loads(lock.decode())["package"]
    for p in sorted(packages, key=lambda p: (p["name"], p["version"])):
        pkg, v = p["name"], p["version"]
        if name(pkg) == name(meta["project"]["name"]):
            continue
        field, value, count, review = "", "", "", "missing-distribution"
        try:
            d = metadata.distribution(pkg)
        except metadata.PackageNotFoundError:
            d = None
        if d and d.version == v:
            m, paths = d.metadata, d.files or []
        elif options.include_windows and pkg in {"colorama", "win32-setctime"}:
            m, paths = wheel_metadata(p)
        else:
            m, paths = None, []
        if m is not None:
            field = "License-Expression" if m.get("License-Expression") else "License"
            value = m.get(field, "").strip()
            if not re.fullmatch(r"[A-Za-z0-9(][A-Za-z0-9() ./+:_-]{0,95}", value):
                hints = [
                    s.split("::")[-1].strip()
                    for s in m.get_all("Classifier", [])
                    if s.startswith("License ::")
                ]
                value, field = (" / ".join(hints), "Classifier") if hints else ("", "")
            count = sum(
                1 for f in paths if re.match(r"(?i)^(licen[cs]e|copying|notice)", f.name)
            )
            review = "verify-terms" if value else "manual-metadata"
        writer.writerow(
            [
                pkg,
                v,
                "+".join(scopes.get(name(pkg), ["transitive"])),
                field,
                value,
                count,
                review,
            ]
        )
    print("uv.lock SHA-256", hashlib.sha256(lock).hexdigest(), file=sys.stderr)


if __name__ == "__main__":
    main()
