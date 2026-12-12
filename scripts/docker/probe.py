"""Small standard-library helpers for macOS Bash 3.2 (no GNU timeout or jq needed)."""

import hashlib
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path


def bounded(seconds, command):
    # Keep the Docker CLI and plugin in the same killable process group.
    with subprocess.Popen(command, start_new_session=True, stderr=subprocess.PIPE) as process:
        try:
            _, err = process.communicate(timeout=int(seconds))
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            return 124
        if process.returncode:
            reason = "command failed"
            for token in ("timeout", "denied", "not found", "429", "no such", "conflict"):
                if token in err.decode(errors="replace").lower():
                    reason = token
                    break
            print(f"{command[0]}: {reason} ({process.returncode})", file=sys.stderr)
        return process.returncode


def check_http(port, expected, wait=12):
    deadline = time.monotonic() + wait
    while True:
        client = http.client.HTTPConnection("127.0.0.1", int(port), timeout=1)
        try:
            client.request("GET", "/probe.txt")
            result = client.getresponse()
            if result.status != 200 or result.read(128) != expected.encode():
                return 1
            return 0
        except (OSError, http.client.HTTPException):
            if time.monotonic() >= deadline:
                return 124
            time.sleep(0.2)
        finally:
            client.close()


def released(port):
    deadline = time.monotonic() + 8
    while True:
        with socket.socket() as sock:
            sock.settimeout(1)
            if sock.connect_ex(("127.0.0.1", int(port))) != 0:
                return 0
        if time.monotonic() >= deadline:
            return 1
        time.sleep(0.2)


def record(folder, name, start, code):
    code = int(code)
    item = dict(
        test=name,
        required=True,
        duration_ms=round((time.monotonic() - float(start)) * 1000),
        exit_code=code,
        status="FAIL" if code else "PASS",
    )
    with (Path(folder) / "checks.jsonl").open("a", encoding="utf-8") as stream:
        print(json.dumps(item), file=stream)


def main(args):
    action, *values = args
    if action == "exec":
        return bounded(values[0], values[1:])
    if action == "http":
        return check_http(*values)
    if action == "released":
        return released(*values)
    if action == "stamp":
        print(time.monotonic())
    elif action == "record":
        record(*values)
    elif action == "digest":
        print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())
    else:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
