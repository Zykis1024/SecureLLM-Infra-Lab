"""In-cluster sampler. One fresh connection per observation, no transport retries."""

import http.client
import json
import select
import sys
import time
from contextlib import closing

HOST = "gateway-native.sl-dev.svc.cluster.local"


def request(key, chat):
    try:
        with closing(http.client.HTTPConnection(HOST, 8000, timeout=1)) as conn:
            if chat:
                body = {"model": "mock", "messages": [{"role": "user", "content": "sample"}]}
                headers = {"Content-Type": "application/json", "Authorization": "Bearer " + key}
                conn.request("POST", "/v1/chat/completions", json.dumps(body), headers)
            else:
                conn.request("GET", "/health")
            response = conn.getresponse()
            if response.status != 200:
                return "http"
            value = json.load(response)
            if chat:
                valid = value["choices"][0]["message"] == {
                    "role": "assistant",
                    "content": "Mock: sample",
                }
            else:
                valid = value == {"status": "ok"}
            if valid:
                return {None: "A", "candidate": "B"}.get(
                    response.getheader("x-lab-build"), "bad"
                )
            return "bad"
    except (OSError, http.client.HTTPException):
        return "transport"
    except (KeyError, TypeError, ValueError, IndexError):
        return "bad"


def main():
    key = sys.stdin.readline().strip()
    start = time.monotonic()
    rows = []
    next_chat = 0
    while time.monotonic() - start < 180:
        tick = time.monotonic()
        t = round((tick - start) * 1000)
        chat = t >= next_chat
        if chat:
            next_chat = t + 2000
        result = request(key, chat)
        rows.append(
            [t, round((time.monotonic() - start) * 1000), "chat" if chat else "get", result]
        )
        if len(rows) == 1:
            print(result, flush=True)
        wait = max(0, tick + 0.25 - time.monotonic())
        if select.select([sys.stdin], [], [], wait)[0]:
            if sys.stdin.readline().strip() != "stop":
                raise SystemExit(2)
            # Always capture a final business request after controller convergence.
            t = round((time.monotonic() - start) * 1000)
            result = request(key, True)
            rows.append([t, round((time.monotonic() - start) * 1000), "chat", result])
            print(json.dumps(rows), flush=True)
            return
    raise SystemExit(3)


if __name__ == "__main__":
    main()
