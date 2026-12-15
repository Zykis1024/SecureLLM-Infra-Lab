import http.client
import json
import sys
from contextlib import closing

router = "sl-router.sl-dev.svc.cluster.local"


def call(host, path="/health", data=None):
    with closing(http.client.HTTPConnection(router, 8080, timeout=8)) as conn:
        headers = {"Host": host}
        body = None
        if data:
            headers.update(
                {"Content-Type": "application/json", "Authorization": "Bearer " + data["key"]}
            )
            body = json.dumps(
                {"model": "mock", "messages": [{"role": "user", "content": data["text"]}]}
            )
        conn.request("POST" if data else "GET", path, body, headers)
        res = conn.getresponse()
        raw = res.read()
        return res.status, json.loads(raw) if res.status != 404 else {}


def main():
    inputs = json.load(sys.stdin)
    result = {}
    for mode in ("native", "hybrid"):
        host = mode + ".sl.test"
        status, value = call(host)
        if status != 200 or value != {"status": "ok"}:
            raise RuntimeError()
        codes = []
        for text in ("from router", inputs["marker"]):
            status, value = call(
                host, "/v1/chat/completions", dict(key=inputs[mode], text=text)
            )
            if mode == "hybrid" and text == inputs["marker"]:
                if status != 403 or value["error"]["code"] != "input_policy_blocked":
                    raise RuntimeError()
            elif status != 200 or value["choices"][0]["message"]["content"] != "Mock: " + text:
                raise RuntimeError()
            codes.append(status)
        result[mode] = codes
    result["unknown"] = call("unassigned.sl.test")[0]
    print(json.dumps(result))


if __name__ == "__main__":
    main()
