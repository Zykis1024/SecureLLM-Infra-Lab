"""Bounded sequential synthetic requests. No external target or credential inputs."""

import http.client
import json
import time
from contextlib import closing

HOST = "gateway-native.sl-dev.svc.cluster.local"
DURATION = 100
RATE = 210


def main():
    started = time.monotonic()
    count = errors = 0
    while time.monotonic() - started < DURATION and count < RATE * DURATION:
        with closing(http.client.HTTPConnection(HOST, 8000, timeout=2)) as con:
            for _ in range(8):
                tick = time.monotonic()
                if tick - started >= DURATION or count >= RATE * DURATION:
                    break
                count += 1
                try:
                    con.request("GET", "/health")
                    res = con.getresponse()
                    if res.status != 200 or json.load(res) != {"status": "ok"}:
                        raise ValueError("bad response")
                except (OSError, http.client.HTTPException, ValueError):
                    errors += 1
                    time.sleep(0.2)
                    if errors > 5:
                        raise SystemExit(2) from None
                    break
                time.sleep(max(0, tick + 1 / RATE - time.monotonic()))
    print(
        json.dumps(
            dict(requests=count, errors=errors, ms=round(1000 * (time.monotonic() - started)))
        )
    )


if __name__ == "__main__":
    main()
