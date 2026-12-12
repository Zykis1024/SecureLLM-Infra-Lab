"""Run the shared contract against a fixed Compose service. Input is ephemeral JSON."""

import json
import socket
import sys

import httpx

MODES = ("native", "hybrid")


def address(mode):
    if mode not in MODES:
        raise ValueError("unsupported target")
    return f"gateway-{mode}"


class ClientKeys:
    def __init__(self, values):
        self.values = values

    def headers(self, name):
        return {"Authorization": "Bearer " + self.values[name]}

    def check_private(self, text):
        if any(value in text for value in self.values.values()):
            raise ValueError("unexpected identity in response")


def execute(mode, values, contract):
    name = address(mode)
    ip = socket.gethostbyname(name)
    suite = contract(ClientKeys(values), mode=mode)
    with httpx.Client(
        base_url=f"http://{name}:8000", trust_env=False, timeout=8, follow_redirects=False
    ) as client:
        if values:
            suite.run(client)
        else:
            health = client.get("/health")
            if health.status_code != 200 or health.json() != {"status": "ok"}:
                raise RuntimeError("health")
    return dict(service=name, ip=ip, records=suite.records, expected=suite.expected)


if __name__ == "__main__":
    from parity import Suite

    try:
        if len(sys.argv) != 2 or not __debug__:
            raise ValueError
        print(json.dumps(execute(sys.argv[1], json.load(sys.stdin), Suite)))
    except Exception as error:
        print(type(error).__name__, file=sys.stderr)
        raise SystemExit(1) from None
