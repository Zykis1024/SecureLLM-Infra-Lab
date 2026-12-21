"""Exercise disjoint synthetic shards on hosted VMs and restore on a fresh VM."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import experiment, source_digest

SHARDS = ("amd64", "arm64")


def require(ok):
    if not ok:
        raise ValueError("invalid node checkpoint")


def run_id():
    return [
        os.environ.get(key, "local")
        for key in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_SHA")
    ]


def checkpoint(path, name):
    record = experiment(name)
    record["run"] = run_id()
    data = json.dumps(record, sort_keys=True).encode()
    path.write_bytes(data)
    print(hashlib.sha256(data).hexdigest())


def read(path, name, pin):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size < 4096)
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == pin)
    record = json.loads(data)
    require(set(record) == {"run", "day", "total", "scores", "node", "source"})
    require(record["node"] == name and record["source"] == source_digest())
    require(record["run"] == run_id() and type(record["day"]) is int)
    require(record["total"] == 72 * 48080 and len(record["scores"]) == 72)
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=(*SHARDS, "recover"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.role in SHARDS:
        checkpoint(args.folder / (args.role + ".json"), args.role)
    else:
        for shard in SHARDS:
            path = args.folder / (shard + ".json")
            pin = os.environ[shard.upper() + "_PIN"]
            record = read(path, shard, pin)
            for wrong_name, wrong_pin in ((shard, "0" * 64), ("other", pin)):
                try:
                    read(path, wrong_name, wrong_pin)
                except ValueError:
                    pass
                else:
                    raise AssertionError("missing identity guard")
            result = experiment(shard, record)
            require(result["scores"][:72] == record["scores"] and result["total"] == 96 * 48080)
            print(shard, "restored 72, admitted 24, verified duplicate denials and worker loss")
