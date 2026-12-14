"""Verify a small release rehearsal record independently (Python 3.12, no SDK)."""

import hashlib
import json
import os
import re
import zipfile
from datetime import datetime
from pathlib import Path

TARGETS = ("native", "hybrid", "evaluation")
LIMIT = 256 * 1024
HEX = "[0-9a-f]{64}"
ID = "sha256:" + HEX
REPO = "Zykis1024/SecureLLM-Infra-Lab"


def need(ok, why):
    if not ok:
        raise ValueError(why)


def fields(obj, expected):
    need(type(obj) is dict and set(obj) == set(expected.split()), "schema " + expected[:35])


def strict(pairs):
    obj = dict(pairs)
    need(len(pairs) == len(obj), "duplicate key")
    return obj


def invalid(_):
    raise ValueError("non-integer number")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def bound(x):
    return digest(json.dumps(x, sort_keys=True, separators=(",", ":")).encode())


def parse(b):
    need(len(b) <= LIMIT, "record size")
    return json.loads(
        b.decode("utf8"), object_pairs_hook=strict, parse_constant=invalid, parse_float=invalid
    )


def read(path):
    need(
        path.resolve() == path.absolute() and path.is_file() and path.stat().st_size <= LIMIT,
        "record path",
    )
    return parse(path.read_bytes())


def positive(*values):
    need(all(type(i) is int and 0 < i < 2**48 for i in values), "quantity")


def ids(rows):
    need(
        type(rows) is list and 0 < len(rows) <= 128 and all(re.fullmatch(ID, x) for x in rows),
        "layer or image identity",
    )


def checked_set(r, s):
    item = r["sets"][s]
    fields(item, "candidate permit rows")
    c, p, rows = item["candidate"], item["permit"], item["rows"]
    fields(
        c,
        "repo id operation intent instance slot platform "
        "source version config targets evidence",
    )
    need(
        c["repo"] == REPO
        and c["id"] == "1493451478"
        and c["slot"] == s
        and c["intent"] == "loopback"
        and re.fullmatch("sl46-[a-f0-9]{32}", c["instance"])
        and re.fullmatch("[a-f0-9]{32}", c["operation"]),
        "scope",
    )
    need(
        all(bound(c[k]) == bound(r[k]) for k in ("platform", "source", "config", "evidence")),
        "binding",
    )
    fields(p, "kind digest issued expires status")
    positive(p["issued"], p["expires"])
    need(
        timestamp(r["started"]) - 1 <= p["issued"] <= timestamp(r["events"][0]["started"]),
        "permit chronology",
    )
    need(
        p["kind"] == "loopback-only"
        and p["digest"] == bound(c)
        and p["expires"] - p["issued"] == 1800
        and p["status"] == "verified",
        "permit",
    )
    fields(rows, "native hybrid evaluation")
    fields(c["targets"], "native hybrid evaluation")
    for t, row in rows.items():
        fields(
            row,
            "top media manifest config layers blob_bytes source_id consumer target inputs "
            "lock diff_ids files dependencies image_bytes build_ms transfer_ms "
            "resumed sizes runtime",
        )
        need(
            row["target"] == t
            and row["top"] == row["manifest"] == c["targets"][t]
            and row["media"] == "application/vnd.oci.image.manifest.v1+json",
            "manifest",
        )
        ids([row[k] for k in ("top", "config", "source_id", "consumer")])
        need(row["runtime"] == c["version"], "runtime version")
        verify_manifest(row)
        ids(row["layers"])
        ids(row["diff_ids"])
        need(
            len(row["layers"]) == len(row["diff_ids"]) and row["resumed"] is (t == "native"),
            "resume or layers",
        )
        positive(row["blob_bytes"], row["image_bytes"], row["build_ms"], row["transfer_ms"])
        need(
            all(re.fullmatch(HEX, row[k]) for k in ("lock", "inputs", "files", "dependencies")),
            "build inputs",
        )
    need(len({x["lock"] for x in rows.values()}) == 1, "mixed lock")
    return c


def timestamp(v):
    dt = datetime.fromisoformat(v)
    need(dt.utcoffset() is not None and dt.utcoffset().total_seconds() == 0, "UTC")
    return dt.timestamp()


def check_inputs(sets):
    # The two gateway stages use the same input files but different dependency profiles.
    for item in sets.values():
        n, h, e = [item["rows"][k] for k in TARGETS]
        need(
            n["inputs"] == h["inputs"] != e["inputs"]
            and n["dependencies"] != h["dependencies"],
            "expected shared gateway sources and different dependencies",
        )
    for t in TARGETS:
        a, b = [sets[s]["rows"][t] for s in "ab"]
        need(
            a["inputs"] != b["inputs"] and a["lock"] != b["lock"] and a["files"] != b["files"],
            "unchanged RC projection",
        )


def verify_manifest(row):
    sizes = row["sizes"]
    need(type(sizes) is list and len(sizes) == 1 + len(row["layers"]), "descriptor count")
    positive(*sizes)
    need(sum(sizes[1:]) == row["blob_bytes"], "descriptor sizes")
    media = "application/vnd.oci.image."
    manifest = dict(
        schemaVersion=2,
        mediaType=row["media"],
        config=dict(mediaType=media + "config.v1+json", size=sizes[0], digest=row["config"]),
        layers=[
            dict(mediaType=media + "layer.v1.tar+gzip", size=n, digest=d)
            for n, d in zip(sizes[1:], row["layers"], strict=True)
        ],
    )
    need("sha256:" + bound(manifest) == row["top"], "distribution identity")


def validate(r):
    fields(
        r,
        "schema started source evidence config platform sets events ghcr integration "
        "final elapsed_ms cleaned tools",
    )
    positive(r["schema"], r["elapsed_ms"])
    need(
        r["schema"] == 1 and r["ghcr"] == "BLOCKED" and r["cleaned"] is True, "scope or cleanup"
    )
    fields(r["tools"], "server compose buildx sdk")
    need(
        r["tools"]["sdk"] == "0.25.0"
        and all(re.fullmatch(r"[a-zA-Z0-9.+_-]{1,60}", v) for v in r["tools"].values()),
        "tools",
    )
    src = r["source"]
    hosted = "run" in src
    fields(src, "checkout tree schema" + (" run attempt" if hosted else ""))
    positive(src["schema"])
    need(
        src["schema"] == 1
        and all(re.fullmatch("[a-f0-9]{40}", src[k]) for k in ("checkout", "tree"))
        and re.fullmatch(HEX, r["evidence"])
        and re.fullmatch(HEX, r["config"]),
        "identity",
    )
    if hosted:
        need(
            all(re.fullmatch("[1-9][0-9]*", src[k]) for k in ("run", "attempt"))
            and r["platform"] == "linux/amd64",
            "hosted source",
        )
    else:
        need(
            bound(src) == r["evidence"] and r["platform"] in ("linux/amd64", "linux/arm64"),
            "local",
        )
    fields(r["sets"], "a b")
    a, b = [checked_set(r, k) for k in "ab"]
    need(a["instance"] == b["instance"] and a["operation"] != b["operation"], "operations")
    n = r"(?:0|[1-9][0-9]{0,7})"
    match = re.fullmatch(rf"({n}\.{n}\.{n})(?:rc([1-9][0-9]{{0,7}}))?", b["version"])
    need(
        match
        and a["version"] == match[1] + "rc" + str(int(match[2]) - 1 if match[2] else 1)
        and not a["version"].endswith("rc0"),
        "version ordering",
    )
    check_inputs(r["sets"])
    for key in ("top", "consumer", "config", "source_id"):
        need(
            len({row[key] for x in r["sets"].values() for row in x["rows"].values()}) == 6,
            "mixed identities",
        )

    def links(s):
        return {
            k: r["sets"][s]["rows"][t]["consumer"]
            for k, t in (
                ("gateway-native", "native"),
                ("gateway-hybrid", "hybrid"),
                ("evaluation", "evaluation"),
                ("evaluation-reader", "evaluation"),
            )
        }

    integration = r["integration"]
    fields(integration, "digest topologies dual volume reproduced persisted")
    want = links("b")
    need(
        integration["topologies"] == ["dual", "hybrid", "native", "volume"]
        and integration["reproduced"] is integration["persisted"] is True
        and re.fullmatch(HEX, integration["digest"])
        and integration["volume"]
        == {k: v for k, v in want.items() if k.startswith("evaluation")}
        and integration["dual"]
        == {
            "gateway-native": want["gateway-native"],
            "gateway-hybrid": want["gateway-hybrid"],
            "integration-client": want["evaluation"],
        },
        "integration",
    )
    last = timestamp(r["started"])
    sets = {s: bound(r["sets"][s]["candidate"]) for s in "ab"}
    for i, (s, event) in enumerate(zip("ababa", r["events"], strict=True)):
        fields(
            event,
            "slot started observed images digest healthy_ms business_ms samples "
            "elapsed_ms expected cleaned code",
        )
        v = r["sets"][s]["candidate"]["version"]
        need(
            event["slot"] == s
            and event["digest"] == sets[s]
            and event["images"] == links(s)
            and event["observed"] == {"native": v, "hybrid": v}
            and event["samples"] == [60, 60]
            and event["cleaned"] is True,
            "activation",
        )
        need(
            type(event["code"]) is int
            and event["code"] == (6 if i == 3 else 0)
            and event["expected"] == (a["version"] if i == 3 else v),
            "fault not preserved",
        )
        positive(event["healthy_ms"], event["business_ms"], event["elapsed_ms"])
        need(
            event["healthy_ms"]
            <= event["business_ms"]
            <= event["elapsed_ms"]
            <= r["elapsed_ms"]
            and timestamp(event["started"]) >= last,
            "timing",
        )
        last = timestamp(event["started"])
    f = r["final"]
    fields(f, "schema operation sets config active previous pending status updated failure")
    positive(f["schema"])
    need(
        f["schema"] == 1
        and f["sets"] == sets
        and f["active"] == f["previous"] == sets["a"]
        and f["pending"] is None
        and f["failure"] == 6
        and f["status"] == "rolled_back"
        and f["config"] == r["config"]
        and timestamp(f["updated"]) >= last
        and re.fullmatch("[a-f0-9]{32}", f["operation"]),
        "recovery",
    )


def verify(path, expected, archive=None):
    need(
        path.absolute() == path.resolve() and path.is_file() and path.stat().st_size <= LIMIT,
        "path",
    )
    data = path.read_bytes()
    if archive is not None:
        need(digest(data) == archive, "archive digest")
        with zipfile.ZipFile(path) as z:
            (entry,) = z.infolist()
            need(
                entry.filename == entry.orig_filename == "delivery.json"
                and entry.file_size <= LIMIT
                and (entry.external_attr >> 16) & 0o170000 in (0, 0o100000),
                "ZIP member",
            )
            data = z.read(entry)
    need(digest(data) == expected, "record digest")
    r = parse(data)
    validate(r)
    return dict(
        source=r["source"],
        evidence=r["evidence"],
        digest=expected,
        version=r["sets"]["b"]["candidate"]["version"],
        platform=r["platform"],
    )


def hosted_export(path, checksum, version, source):
    root = Path(os.environ["RUNNER_TEMP"]) / "sl46"
    root.mkdir()
    (root / "delivery.json").write_bytes(path.read_bytes())
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
        print(f"name=sl46-rehearsal-{version}-{source['run']}-{source['attempt']}", file=out)
        print("digest=" + checksum, file=out)


def hosted():
    env = os.environ
    files = list((Path(env["RUNNER_TEMP"]) / "sl46/download").rglob("*"))
    (path,) = [f for f in files if f.is_file()]
    row = verify(path, env["DELIVERY_SHA256"], env["ARCHIVE"])
    source = dict(
        schema=1,
        checkout=env["GITHUB_SHA"],
        tree=env["EXPECTED_TREE"],
        run=env["GITHUB_RUN_ID"],
        attempt=env["GITHUB_RUN_ATTEMPT"],
    )
    v = row["version"].replace("rc", "-rc.")
    need(
        source == row["source"]
        and env["GITHUB_REPOSITORY"] == REPO
        and env["GITHUB_REPOSITORY_ID"] == "1493451478"
        and row["evidence"] == env["MANIFEST"]
        and re.fullmatch("[1-9][0-9]*", env["ARTIFACT_ID"])
        and env["NAME"] == f"sl46-rehearsal-{v}-{source['run']}-{source['attempt']}",
        "CI mismatch",
    )
    row.update(artifact=env["ARTIFACT_ID"], archive=env["ARCHIVE"], name=env["NAME"])
    with Path(env["GITHUB_OUTPUT"]).open("a") as output:
        print("delivery=" + row["digest"], file=output)
    print("DELIVERY_RECORD=" + json.dumps(row, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    hosted()
