"""In-cluster synthetic client. Input arrives only on stdin, output is a fixed verdict."""

import http.client
import json
import os
import socket
import sys


def probe():
    service, token = sys.stdin.read().splitlines()
    host = "gateway.sl-lab.svc.cluster.local"
    if socket.gethostbyname(host) != service or os.getuid() != 65532:
        raise RuntimeError("client")
    client = http.client.HTTPConnection(host, 8000, timeout=5)
    client.request("GET", "/health")
    response = client.getresponse()
    if response.status != 200 or json.load(response) != {"status": "ok"}:
        raise RuntimeError("health")
    content = json.dumps(
        dict(model="mock", messages=[dict(role="user", content="Hello cluster")])
    )
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + token}
    client.request("POST", "/v1/chat/completions", content, headers)
    response = client.getresponse()
    if response.status != 200 or json.load(response)["choices"][0]["message"] != dict(
        role="assistant", content="Mock: Hello cluster"
    ):
        raise RuntimeError("chat")
    client.close()
    print("dns health chat")


if __name__ == "__main__":
    probe()
