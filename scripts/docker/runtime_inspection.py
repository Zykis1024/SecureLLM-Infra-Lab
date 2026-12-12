"""Read only selected fields on run-owned containers. Never export inspect or Env."""

import json

from .images import require
from .native import COMMAND
from .runtime_policy import TMP

FIELDS = (
    "Image Config.User Config.Cmd Config.Entrypoint Config.WorkingDir Config.StopTimeout "
    "Config.Healthcheck HostConfig.Privileged HostConfig.CapAdd HostConfig.CapDrop "
    "HostConfig.SecurityOpt HostConfig.ReadonlyRootfs HostConfig.PidMode HostConfig.IpcMode "
    "HostConfig.NetworkMode HostConfig.Devices HostConfig.DeviceRequests "
    "HostConfig.NanoCpus HostConfig.Memory HostConfig.MemorySwap HostConfig.PidsLimit "
    "HostConfig.Tmpfs HostConfig.Init HostConfig.PortBindings Mounts"
).split()


def selector(field):
    if field in {"HostConfig.Init", "HostConfig.Tmpfs", "Config.Healthcheck"}:
        parent, key = field.split(".")
        return "{{json (index ." + parent + ' "' + key + '")}}'
    return "{{json ." + field + "}}"


FORMAT = "[" + ",".join(map(selector, FIELDS)) + "]"
PROCESS = """
import os,json,sys,tempfile
from pathlib import Path
fields=dict(x.split(':',1) for x in Path('/proc/1/status').read_text().splitlines() if ':' in x)
print(json.dumps(dict(uid=int(fields['Uid'].split()[1]),gid=int(fields['Gid'].split()[1]),
 python_uid=os.geteuid(),python_gid=os.getegid(),home=os.environ['HOME'],cwd=os.getcwd(),
 temp=tempfile.gettempdir(),interpreter=sys.prefix,policy=os.access('config/security.yaml',os.R_OK),
 root_ro=bool(os.statvfs('/').f_flag & os.ST_RDONLY),
 no_new_privileges=int(fields['NoNewPrivs']),effective_caps_zero=int(fields['CapEff'],16)==0)))
"""


def expected(policy, target, profile, image, command, mounts):
    goal, p = policy.select(target, profile)
    service = target != "evaluation"
    return {
        "Image": image,
        "Config.User": policy.user,
        "Config.Entrypoint": None if service else ["python", "-m", "evaluation"],
        "Config.Cmd": COMMAND.split() if service else list(command),
        "Config.WorkingDir": "/app",
        "Config.StopTimeout": p.stop_seconds,
        "healthcheck": service,
        "HostConfig.Privileged": False,
        "HostConfig.CapAdd": [],
        "HostConfig.CapDrop": p.cap_drop,
        "HostConfig.SecurityOpt": ["no-new-privileges=true"] if p.no_new_privileges else [],
        "HostConfig.ReadonlyRootfs": p.read_only,
        "HostConfig.PidMode": "",
        "HostConfig.IpcMode": "private",
        "HostConfig.NetworkMode": goal.network,
        "HostConfig.Devices": [],
        "HostConfig.DeviceRequests": [],
        "HostConfig.NanoCpus": policy.cpu_millis * 1000000,
        "HostConfig.Memory": policy.memory_mib * 1048576,
        "HostConfig.PidsLimit": p.pids_limit,
        "HostConfig.Tmpfs": {"/tmp": TMP.split(":", 1)[1]} if p.tmpfs else {},
        "HostConfig.Init": policy.init,
        "ports": ["127.0.0.1::8000"] if service else [],
        "mounts": mounts,
        "sources_match": True,
    }


def normalize(raw, sources):
    require(all(k in raw for k in FIELDS), "missing inspect field")
    out = dict(raw)
    for k in ("CapAdd", "CapDrop", "SecurityOpt", "Devices", "DeviceRequests"):
        key = "HostConfig." + k
        if out[key] is None:
            out[key] = []
    for key, default in (("HostConfig.Tmpfs", {}), ("HostConfig.Init", False)):
        if out[key] is None:
            out[key] = default
    health = out.pop("Config.Healthcheck")
    out["healthcheck"] = (
        None
        if health is not None and "/health" not in str(health.get("Test"))
        else health is not None
    )
    ports = out.pop("HostConfig.PortBindings")
    out["ports"] = (
        []
        if not ports
        else [
            f"{item['HostIp']}:{item['HostPort']}:{key.removesuffix('/tcp')}"
            if key.endswith("/tcp")
            else "invalid"
            for key, items in ports.items()
            for item in items
        ]
    )
    mounts = out.pop("Mounts")
    out["mounts"] = sorted([m["Destination"], m["Type"], m["RW"]] for m in mounts)
    out["sources_match"] = all(sources.get(m["Destination"]) == m["Source"] for m in mounts)
    return out


def checks(want, got):
    result = []
    for key, value in want.items():
        ok = key in got and json.dumps(value, sort_keys=True) == json.dumps(
            got[key], sort_keys=True
        )
        result.append(
            dict(
                check_id=key,
                expected=value,
                observed=got[key] if ok else None,
                status="PASS" if ok else "FAIL",
                reason="matched" if ok else "missing or different (redacted)",
            )
        )
    return result


def verify(lab, cid, command=(), sources=None, process=True):
    sources = sources or {}
    require(cid in lab.owned(), "container outside run")
    mounts = sorted([dst, "bind", dst == "/results"] for dst in sources)
    want = expected(lab.policy, lab.target, lab.profile, lab.image, command, mounts)
    fields = json.loads(lab.docker("container", "inspect", "--format", FORMAT, cid))
    raw = dict(zip(FIELDS, fields, strict=True))
    got = normalize(raw, sources)
    if process:
        proc = json.loads(lab.docker("exec", cid, "python", "-c", PROCESS))
        want.update(
            uid=65532,
            gid=65532,
            python_uid=65532,
            python_gid=65532,
            home="/tmp",
            cwd="/app",
            temp="/tmp",
            interpreter="/app/.venv",
            policy=True,
            root_ro=lab.profile == "hardened",
            no_new_privileges=int(lab.profile == "hardened"),
            effective_caps_zero=True,
        )
        got.update(proc)
    rows = checks(want, got)
    entry = dict(
        target=lab.target,
        profile=lab.profile,
        run_id=lab.run_id,
        process_observed=process,
        memory_swap_bytes=raw["HostConfig.MemorySwap"],
        checks=rows,
    )
    lab.observations.append(entry)
    lab.save("runtime-validation", lab.observations)
    failed = [r["check_id"] for r in rows if r["status"] != "PASS"]
    if failed:
        print("Configuration mismatch", failed)
        raise RuntimeError("profile validation failed")
