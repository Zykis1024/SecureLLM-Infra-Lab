"""In-cluster synthetic client. Read transient input on stdin and emit fixed verdicts."""

import http.client
import json
import os
import socket
import sys
import time

HOST = "gateway.sl-lab.svc.cluster.local"


def connect(service):
    # EndpointSlice publication can precede DNS or network convergence.
    for attempt in range(1, 7):
        client = http.client.HTTPConnection(HOST, 8000, timeout=3)
        try:
            if socket.gethostbyname(HOST + ".") != service:
                raise RuntimeError("address")
            client.request("GET", "/health")
            response = client.getresponse()
            if response.status != 200 or json.load(response) != {"status": "ok"}:
                raise RuntimeError("health")
            return client, attempt
        except (OSError, http.client.HTTPException):
            client.close()
            if attempt == 6:
                raise RuntimeError("transport") from None
            time.sleep(1)


def probe():
    service, token = sys.stdin.read().splitlines()
    if os.getuid() != 65532:
        raise RuntimeError("uid")
    client, attempt = connect(service)
    try:
        content = json.dumps(
            dict(model="mock", messages=[dict(role="user", content="Hello cluster")])
        )
        headers = {"Content-Type": "application/json", "Authorization": "Bearer " + token}
        # Never resubmit an application request with uncertain completion.
        client.request("POST", "/v1/chat/completions", content, headers)
        response = client.getresponse()
        if response.status != 200 or json.load(response)["choices"][0]["message"] != dict(
            role="assistant", content="Mock: Hello cluster"
        ):
            raise RuntimeError("chat")
    finally:
        client.close()
    print("dns health chat", attempt)


if __name__ == "__main__":
    try:
        probe()
    except RuntimeError as error:
        if str(error) in {"uid", "address", "health", "transport", "chat"}:
            print("failed", str(error))
        else:
            raise
    except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError):
        print("failed response")
