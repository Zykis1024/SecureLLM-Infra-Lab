"""Execute inside the isolated client Pod. Print no headers or message content."""

import http.client
import json
import socket
import sys
import time
from contextlib import closing


def check(condition):
    if not condition:
        raise RuntimeError("unexpected service response")


def post(host, payload, headers):
    # EndpointSlice readiness can precede working TCP connections after a rollout.
    # Retry only connection establishment. Never replay a POST after sending starts.
    for attempt in range(1, 7):
        with closing(http.client.HTTPConnection(host, 8000, timeout=3)) as con:
            try:
                con.connect()
            except OSError:
                if attempt == 6:
                    raise
                time.sleep(1)
                continue
            con.sock.settimeout(15)
            con.request("POST", "/v1/chat/completions", payload, headers)
            response = con.getresponse()
            return response.status, json.load(response), attempt


def run(data):
    mode = data["mode"]
    host = f"gateway-{mode}.sl-dev.svc.cluster.local"
    for attempt in range(1, 7):
        try:
            check(socket.gethostbyname(host + ".") == data["address"])
            with closing(http.client.HTTPConnection(host, 8000, timeout=5)) as con:
                con.request("GET", "/health")
                response = con.getresponse()
                check(response.status == 200 and json.load(response) == {"status": "ok"})
            break
        except (OSError, http.client.HTTPException):
            if attempt == 6:
                raise
            time.sleep(1)
    codes = []
    connects = []
    for text in ["Hello cluster", data["marker"]]:
        headers = {"Content-Type": "application/json", "Authorization": "Bearer " + data["key"]}
        payload = json.dumps({"model": "mock", "messages": [{"role": "user", "content": text}]})
        status, body, attempts = post(host, payload, headers)
        connects.append(attempts)
        codes.append(status)
        if mode == "hybrid" and text == data["marker"]:
            check(status == 403 and body["error"]["code"] == "input_policy_blocked")
        else:
            check(
                status == 200
                and body["choices"][0]["message"]
                == {"role": "assistant", "content": "Mock: " + text}
            )
    return dict(health_attempts=attempt, chat=codes[0], marker=codes[1], connects=connects)


if __name__ == "__main__":
    print(json.dumps(run(json.load(sys.stdin))))
