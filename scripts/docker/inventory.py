"""Component inventory for these Debian/Python images. No registry or scanner required."""

import json
from datetime import UTC, datetime
from uuid import uuid4

from .images import require, sha

TOOL = "securellm-inventory"
VERSION = "1.0.0"
PROBE = """
import json,platform,subprocess
print(json.dumps(dict(
 os=platform.freedesktop_os_release()["PRETTY_NAME"],
 packages=subprocess.check_output(["dpkg-query","-W","-f=" +
     "${db:Status-Status}\\t${Package}\\t${Version}\\t${Architecture}\\n"],text=True))))
"""


def installed(text):
    versions = {}
    for line in text.splitlines():
        status, name, version, arch = line.split("\t")
        if status != "installed":
            continue
        require(all(x.strip() for x in (name, version, arch)), "empty package field")
        key = (name, arch)
        require(versions.setdefault(key, version) == version, "version conflict")
    require(versions, "no installed packages")
    return [dict(name=k[0], architecture=k[1], version=v) for k, v in sorted(versions.items())]


def bom(record):
    source = record["image_source_commit"]
    items = [
        ("application", "gateway", "securellm-" + record["target"], source),
        ("application", "interpreter", "CPython", record["python_version"]),
    ]
    items.extend(("library", "python", n, v) for n, v in sorted(record["python"].items()))
    items.extend(
        ("library", "dpkg-" + p["architecture"], p["name"], p["version"])
        for p in record["debian"]
    )
    components = []
    for kind, group, name, version in items:
        require(name and version, "invalid component")
        components.append(
            {
                "type": kind,
                "bom-ref": group + ":" + name,
                "group": group,
                "name": name,
                "version": version,
            }
        )
    require(len({x["bom-ref"] for x in components}) == len(components), "duplicate component")
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "serialNumber": "urn:uuid:" + str(uuid4()),
        "metadata": {
            "timestamp": record["recorded_at"],
            "tools": {
                "components": [{"type": "application", "name": TOOL, "version": VERSION}]
            },
            "component": {
                "type": "container",
                "name": record["image_reference"],
                "version": record["image_id"],
            },
        },
        "components": components,
    }


def collect(lab, info, history):
    raw = json.loads(
        lab.docker(
            "run",
            "--rm",
            "--label",
            lab.label,
            *lab.policy.options(lab.target, "hardened", publish=False),
            "--entrypoint",
            "python",
            lab.image,
            "-c",
            PROBE,
        )
    )
    packages = info["runtime"]["packages"]
    require(
        packages and len(packages) == history["installed_package_count"], "python package count"
    )
    record = dict(
        target=lab.target,
        tool=TOOL,
        tool_version=VERSION,
        recorded_at=datetime.now(UTC).isoformat(timespec="seconds"),
        image_id=lab.image,
        image_reference=history["versioned_reference"],
        image_source_commit=info["source_commit"],
        base=history["base_image"],
        os=raw["os"],
        architecture=info["architecture"],
        python_version=info["runtime"]["python_version"],
        python=packages,
        nemo_version=packages.get("nemoguardrails"),
        httpx_version=packages.get("httpx"),
        debian=installed(raw["packages"]),
    )
    lab.save("inventory", record)
    lab.save("cyclonedx", bom(record))
    lab.save(
        "digests",
        {f: sha((lab.out / f).read_bytes()) for f in ("inventory.json", "cyclonedx.json")},
    )
    print("Components", lab.target, len(packages), "python", len(record["debian"]), "dpkg")
