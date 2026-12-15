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
    for text in ["Hello cluster", data["marker"]]:
        headers = {"Content-Type": "application/json", "Authorization": "Bearer " + data["key"]}
        payload = json.dumps({"model": "mock", "messages": [{"role": "user", "content": text}]})
        with closing(http.client.HTTPConnection(host, 8000, timeout=15)) as con:
            con.request("POST", "/v1/chat/completions", payload, headers)
            response = con.getresponse()
            body = json.load(response)
            codes.append(response.status)
            if mode == "hybrid" and text == data["marker"]:
                check(
                    response.status == 403 and body["error"]["code"] == "input_policy_blocked"
                )
            else:
                check(
                    response.status == 200
                    and body["choices"][0]["message"]
                    == {"role": "assistant", "content": "Mock: " + text}
                )
    return dict(health_attempts=attempt, chat=codes[0], marker=codes[1])


if __name__ == "__main__":
    print(json.dumps(run(json.load(sys.stdin))))
