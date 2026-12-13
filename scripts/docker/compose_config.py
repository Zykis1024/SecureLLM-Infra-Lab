"""Validated Compose declarations, runtime projections and immutable image references."""

import json
import re
from pathlib import Path

import yaml

from app.access.config import LIMIT, REGISTRY, WINDOW

from . import catalog
from . import runtime_inspection as ri
from .images import encoded, inputs, require, sha
from .runtime_policy import StrictLoader, load

ROOT = Path("artifacts/phase-3.5")
FILE = Path("compose.yaml")
LABEL = "lab.securellm.phase35"
PROJECT = "com.docker.compose.project"
SERVICE = "com.docker.compose.service"
NETWORK = "gateway-network"
VOLUME = "evaluation-results"
CLIENT = "integration-client"
WRITER = "evaluation"
READER = "evaluation-reader"
TARGETS = ("native", "hybrid")
PROFILES = {
    "gateway-native": "native",
    "gateway-hybrid": "hybrid",
    WRITER: "evaluation",
    READER: "review",
    CLIENT: "integration",
}
MOUNTS = {
    "integration/compose/client.py": "/app/compose_client.py",
    "scripts/docker/parity.py": "/app/parity.py",
}
HISTORY = json.loads(Path("experiments/phase-3.3/build-manifest.json").read_text())
POLICY, POLICY_SHA = load()


def selected():
    active = catalog.active()
    return active[0] if active else HISTORY


def modes(selection):
    require(selection in (*TARGETS, "dual"), "selection")
    return TARGETS if selection == "dual" else (selection,)


def gateway(mode):
    require(mode in TARGETS, "gateway mode")
    return "gateway-" + mode


def target(name):
    require(name in PROFILES, "service")
    return name[8:] if name.startswith("gateway-") else WRITER


def project_name(run_id):
    require(re.fullmatch(r"[0-9a-f]{32}", run_id) is not None, "run id")
    return "securellm-p35-" + run_id


class ComposeLoader(StrictLoader):
    def construct_mapping(self, node, deep=False):
        # Allow one YAML merge per mapping but reject duplicate explicit keys.
        keys = [k.value for k, _ in node.value]
        require(len(keys) == len(set(keys)), "duplicate key")
        self.flatten_mapping(node)
        return yaml.SafeLoader.construct_mapping(self, node, deep)


def source(*, check_inputs=True):
    require(FILE.resolve() == FILE.absolute(), "compose file")
    for filename in MOUNTS:
        path = Path(filename)
        require(path.is_file() and path.resolve() == path.absolute(), "client input")
    doc = yaml.load(FILE.read_bytes(), Loader=ComposeLoader)
    require(
        set(doc) == {"x-owner", "x-runtime", "x-gateway", "services", "networks", "volumes"},
        "top level",
    )
    require(set(doc["services"]) == set(PROFILES), "services")
    owner = {LABEL: "${COMPOSE_PROJECT_NAME}"}
    require(
        doc["networks"] == {NETWORK: {"driver": "bridge", "labels": owner}},
        "network declaration",
    )
    require(doc["volumes"] == {VOLUME: {"labels": owner}}, "volume declaration")
    for name, service in doc["services"].items():
        require(service["labels"] == owner, "service label")
        check_service(name, service, False)
    if check_inputs:
        for t, h in selected().items():
            require(sha(encoded(inputs(t))) == h["inputs_digest"], "build inputs")
    return doc


def valid_bind(volume, rendered):
    # Compose JSON may elide false fields or the resulting empty bind object.
    # The source YAML is checked first and must always state false explicitly.
    options = volume.get("bind", {} if rendered else None)
    return isinstance(options, dict) and (
        (rendered and not options)
        or (set(options) == {"create_host_path"} and options["create_host_path"] is False)
    )


def check_service(name, s, rendered):
    p = POLICY.hardened
    required = dict(
        user=POLICY.user,
        init=POLICY.init,
        read_only=p.read_only,
        cap_drop=p.cap_drop,
        security_opt=["no-new-privileges=true"],
        tmpfs=[p.tmpfs],
        pids_limit=p.pids_limit,
        stop_grace_period=f"{p.stop_seconds}s",
        profiles=[PROFILES[name]],
        restart="no",
        pull_policy="never",
        image=(selected() if rendered else HISTORY)[target(name)]["versioned_reference"],
    )
    for key, v in required.items():
        require(encoded(s.get(key)) == encoded(v), f"{name} {key}")
    require(
        float(s["cpus"]) == POLICY.cpu_millis / 1000
        and str(s["mem_limit"])
        == (str(POLICY.memory_mib * 1048576) if rendered else f"{POLICY.memory_mib}m"),
        "resource budget",
    )
    allowed = set(required) | {
        "labels",
        "cpus",
        "mem_limit",
        "command",
        "entrypoint",
        "networks",
        "network_mode",
        "volumes",
        "ports",
        "environment",
    }
    require(not set(s) - allowed, "unexpected service option")
    is_gateway = name.startswith("gateway-")
    batch = name in (WRITER, READER)
    require(
        s.get("network_mode") == ("none" if batch else None)
        and list(s.get("networks", {})) == ([] if batch else [NETWORK]),
        "network mode",
    )
    require(
        s.get("entrypoint") == (["python", "-m", "compose_client"] if name == CLIENT else None),
        "entrypoint",
    )
    require(s.get("command") == {CLIENT: ["native"], WRITER: ["validate"]}.get(name), "command")
    env = s.get("environment", {})
    if is_gateway:
        require(
            set(env) == {REGISTRY, LIMIT, WINDOW} and env[LIMIT] == "1" and env[WINDOW] == "3",
            "gateway environment",
        )
        if not rendered:
            require(env[REGISTRY] is None, "injected registry only")
        ports = s["ports"]
        if rendered:
            require(
                len(ports) == 1
                and ports[0].get("host_ip") == "127.0.0.1"
                and ports[0]["target"] == 8000
                and ports[0]["protocol"] == "tcp"
                and not ports[0].get("published"),
                "effective ports",
            )
        else:
            require(ports == [POLICY.select(target(name), "hardened")[0].port], "loopback")
        require(not s.get("volumes"), "gateway mount")
    else:
        require(not env and not s.get("ports"), "unexpected exposure")
        vols = s["volumes"]
        if batch:
            if rendered:
                require(
                    len(vols) == 1
                    and vols[0]["type"] == "volume"
                    and vols[0]["source"] == VOLUME
                    and vols[0]["target"] == "/var/tmp"
                    and bool(vols[0].get("read_only")) == (name == READER),
                    "volume",
                )
            else:
                require(
                    vols == [VOLUME + ":/var/tmp" + (":ro" if name == READER else "")],
                    "volume declaration",
                )
        else:
            require(len(vols) == len(MOUNTS), "client mounts")
            for v, (src, dst) in zip(vols, MOUNTS.items(), strict=True):
                require(
                    v["type"] == "bind"
                    and v["read_only"] is True
                    and v["source"] == (str(Path(src).absolute()) if rendered else "./" + src)
                    and v["target"] == dst
                    and valid_bind(v, rendered),
                    "client file",
                )


def effective(doc, project):
    require(
        doc["name"] == project and set(doc["services"]) == set(PROFILES), "effective services"
    )
    for category, key in (("networks", NETWORK), ("volumes", VOLUME)):
        item = doc[category][key]
        require(
            set(doc[category]) == {key}
            and item["name"] == project + "_" + key
            and item["labels"] == {LABEL: project}
            and not item.get("external")
            and item.get("driver", "local") == ("bridge" if key == NETWORK else "local")
            and not item.get("driver_opts"),
            "resource identity",
        )
    safe = {}
    for name, s in doc["services"].items():
        check_service(name, s, True)
        require(s["labels"] == {LABEL: project}, "labels")
        safe[name] = {
            k: v for k, v in s.items() if k not in ("environment", "labels", "volumes")
        }
        safe[name]["mounts"] = [
            (v["type"], v["target"], bool(v.get("read_only"))) for v in s.get("volumes", [])
        ]
        if name.startswith("gateway-"):
            safe[name]["rate"] = [s["environment"][k] for k in (LIMIT, WINDOW)]
    return safe


def inspect_service(project, service, cid, command=None, process=False, entry=None):
    require(cid in project.ids("container"), "unknown container")
    d = project.docker
    ref = selected()[target(service)]["image_id"]
    fmt = (
        ri.FORMAT[:-1] + ",{{json .HostConfig.RestartPolicy.Name}},{{json .Config.Labels}},"
        "{{json .NetworkSettings.Networks}}]"
    )
    values = json.loads(d("container", "inspect", "--format", fmt, cid))
    restart, labels, nets = values[-3:]
    require(
        labels.get(PROJECT) == project.name
        and labels.get(SERVICE) == service
        and labels.get(LABEL) == project.name,
        "service owner",
    )
    raw = dict(zip(ri.FIELDS, values[:-3], strict=True))
    mounts = raw["Mounts"]
    batch = service in (WRITER, READER)
    client = service == CLIENT
    expected_mounts = []
    if client:
        expected_mounts = sorted([[dst, "bind", False] for dst in MOUNTS.values()])
        require(
            {m["Destination"]: m["Source"] for m in mounts}
            == {dst: str(Path(src).absolute()) for src, dst in MOUNTS.items()},
            "client bind",
        )
    if batch:
        expected_mounts = [["/var/tmp", "volume", service == WRITER]]
        require(len(mounts) == 1 and mounts[0]["Name"] == project.volume, "storage")
    network = "none" if batch else project.network
    want = ri.expected(POLICY, target(service), "hardened", ref, command or (), expected_mounts)
    want["HostConfig.NetworkMode"] = network
    if client or entry:
        want["Config.Entrypoint"] = entry or ["python", "-m", "compose_client"]
    want["restart"] = "no"
    got = ri.normalize(raw, {m["Destination"]: m["Source"] for m in mounts})
    got["restart"] = restart
    require(set(nets) == {network}, "network membership")
    if process:
        live = json.loads(d("exec", cid, "python", "-c", ri.PROCESS))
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
            root_ro=True,
            no_new_privileges=1,
            effective_caps_zero=True,
        )
        got.update(live)
    errors = [r["check_id"] for r in ri.checks(want, got) if r["status"] != "PASS"]
    if errors:
        print("Runtime mismatch", service, errors, flush=True)
        raise RuntimeError("engine settings")
    if entry:
        want["Config.Cmd"] = ["verified helper", sha(encoded(command))]
    project.report["checks"].append(
        dict(service=service, container=cid, process=process, matched=want)
    )
    return nets[network].get("IPAddress")
