"""Rebuild the two offline pages shown on the project homepage, from the repo root."""

import asyncio
import hashlib
import json
import os
import secrets
from html import escape
from pathlib import Path
from string import Template

import httpx

from app.access.config import AccessConfig
from app.adapters import MockModel
from app.factory import create_app
from scripts.ops.obs_record import verify

HERE = Path(__file__).resolve().parent
DEST = Path("artifacts/demo")
BENCH = Path("experiments/phase-6/preview.json")


class CountingMock(MockModel):
    def __init__(self):
        self.calls = 0

    async def complete(self, messages):
        self.calls += 1
        return await super().complete(messages)


async def exercise():
    os.environ["SECURELLM_GUARDRAILS_MODE"] = "native"
    token = secrets.token_urlsafe(32)
    access = AccessConfig((("demo", hashlib.sha256(token.encode()).hexdigest()),))
    events = []
    model = CountingMock()
    api = create_app(adapter=model, access=access, audit_sink=events.append)
    cases = [
        ("hello", "ALLOW", 200, 1, "Mock: hello"),
        ("demo@example.com", "MASK", 200, 1, "Mock: [EMAIL]"),
        ("[DEMO_BLOCK]", "BLOCK", 403, 0, "input_policy_blocked"),
    ]
    rows = []
    async with (
        api.router.lifespan_context(api),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api), base_url="http://demo", trust_env=False
        ) as client,
    ):
        for text, action, code, count, expected in cases:
            events.clear()
            before = model.calls
            res = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer " + token},
                json={"messages": [{"role": "user", "content": text}]},
            )
            data = res.json()
            output = (
                data["choices"][0]["message"]["content"]
                if res.is_success
                else data["error"]["code"]
            )
            audit = [json.loads(line) for line in events]
            actual = [
                (e["stage"], e["action"])
                for e in audit
                if e["event_type"] == "security_decision"
            ]
            path = [("INPUT", action)] + ([("OUTPUT", "ALLOW")] if count else [])
            calls = model.calls - before
            if (actual, res.status_code, calls, output) != (path, code, count, expected):
                raise RuntimeError("Demo contract changed. Review before exporting.")
            rows.append([text, actual[0][1], calls, res.status_code, output])
    return rows


def page(name, step, source, title, lead, body, footer):
    template = Template((HERE / "page.html").read_text(encoding="utf-8"))
    result = template.substitute(
        step=step, source=source, title=title, lead=lead, body=body, footer=footer
    )
    (DEST / (name + ".html")).write_text(result, encoding="utf-8")


def main():
    rows = asyncio.run(exercise())
    stats = verify(json.loads(BENCH.read_bytes()))
    DEST.mkdir(parents=True, exist_ok=True)
    table = (
        "<table><thead><tr><th>Message</th><th>Input</th><th>Model calls</th>"
        "<th>HTTP</th><th>Response</th></tr></thead><tbody>"
    )
    for text, action, calls, code, output in rows:
        print(action, code, calls, output)
        table += (
            f'<tr><td>{escape(text)}</td><td><b class="{action}">{action}</b></td>'
            f"<td>{calls}</td><td>{code}</td><td>{escape(output)}</td></tr>"
        )
    page(
        "gateway",
        "01",
        "ASGI  /  LOCAL RUN",
        "One route, three decisions",
        "POST /v1/chat/completions &nbsp; · &nbsp; Native rules &nbsp; · &nbsp; Mock model",
        table + "</tbody></table>",
        "Synthetic messages only &nbsp; / &nbsp; No external provider",
    )
    results = stats["results"]
    peak = max(v["p95_ms"] for v in results)
    chart = '<div class="graph"><div class="legend">Workers &nbsp; / &nbsp; P95 in ms</div>'
    for workers in sorted({v["workers"] for v in results}):
        chart += f'<div class="group"><strong>{workers}</strong><section>'
        for mode in ("native", "hybrid"):
            (v,) = [r for r in results if r["mode"] == mode and r["workers"] == workers]
            value = v["p95_ms"]
            chart += (
                f'<div class="series {mode}">{mode.title()}'
                f'<i style="width:{value / peak * 64:.3f}%"></i>'
                f"<span>{value:.4f}</span></div>"
            )
        chart += "</section></div>"
    total = sum(v["count"] for v in results)
    print("Archived timed requests", total)
    page(
        "latency",
        "02",
        "PHASE 6  /  ARCHIVED",
        "Mock gateway latency",
        f"{total:,} timed requests &nbsp; · &nbsp; Client wall time &nbsp; · Linux ARM64",
        chart + "</div>",
        "Recomputed from experiments/phase-6/preview.json &nbsp; / &nbsp; Local benchmark",
    )


if __name__ == "__main__":
    main()
