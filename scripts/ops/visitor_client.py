import http.client
import json
import socket
from contextlib import closing


def main():

    with closing(http.client.HTTPConnection("sl-router", 8080, timeout=3)) as con:
        con.request("GET", "/health", headers={"Host": "native.sl.test"})
        r = con.getresponse()
        if r.status != 200 or json.load(r) != {"status": "ok"}:
            raise RuntimeError()
    out = []
    for mode in ("native", "hybrid"):
        ip = socket.gethostbyname("gateway-" + mode)
        try:
            with socket.create_connection((ip, 8000), timeout=2):
                out.append("direct")
        except (TimeoutError, ConnectionRefusedError):
            out.append("blocked")
    print(json.dumps(out))


if __name__ == "__main__":
    main()
