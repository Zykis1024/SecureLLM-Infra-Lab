<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/wordmark-dark.svg">
    <img width="470" src="docs/media/wordmark.svg" alt="SecureLLM-Infra-Lab">
  </picture>
</p>

<div align="center">

See exactly what reaches your LLM. A FastAPI gateway for input masking, reply checks and shared budgets.

**[Quick start](#quick-start)**　 · 　[Watch demo](https://zykis1024.github.io/SecureLLM-Infra-Lab/#gateway)　 · 　[Docs](docs/README.md)　 · 　[简体中文](README.md)

</div>

[![Three requests through the gateway. Allow a greeting, mask an email, block a marker.](docs/media/replay.gif)](https://zykis1024.github.io/SecureLLM-Infra-Lab/#gateway)

<div align="center">

[Replay script](docs/demo/report.py)　 · 　[Rebuild clips](docs/demo/record/README.md)　 · 　[![CI](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/workflows/ci.yml)

</div>

Both requests return `200`. The model sees `hello` unchanged and `[EMAIL]` in place of `demo@example.com`. The teaching marker `[DEMO_BLOCK]` returns `403` with **zero model calls**. [Static results](docs/media/gateway.png)

## Quick start

Install **Python 3.12** and [uv](https://docs.astral.sh/uv/). Run these commands at the repository root. The first sync needs a package index or a populated cache. The demo itself works offline without Docker, a GPU, model weights or a provider key.

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -B -m docs.demo.report
```

Open `artifacts/demo/gateway.html` for this run. The second report, `latency.html`, uses archived data. [Demo guide](docs/demo/README.md) · [Troubleshooting](docs/troubleshooting.md)

## Two more experiments

- **Do 24 concurrent retries lead to 24 charges?** Four gateways share a [Redis ledger](docs/distributed-quota.md). One request succeeds and incurs a charge.
- **Who can reach the local model?** Inspect mutual TLS and a single-use grant in the [ModelShield integration](docs/modelshield.md).

## Measured latency

![Client P95 latency in milliseconds for two Mock gateways with 1, 4 and 8 concurrent workers](docs/media/latency.png)

In a short Linux ARM64 run with four concurrent clients, P95 was **1.09 ms** for Native and **1.68 ms** for Hybrid. The Mock backend excludes real inference time.

[Experiments](experiments/README.md) · [Request lifecycle](docs/system-design.md) · [API reference](REFERENCE.md) · [Deployment and limits](docs/tour.md)

Use synthetic inputs. Explicitly enabling and selecting DeepSeek sends processed context to an external service and may incur charges. [v0.1.0 release notes](RELEASE_NOTES.md)

---

[Security](SECURITY.md) · [Contribute](CONTRIBUTING.md) · [Apache-2.0](LICENSE) · [Third-party software](THIRD_PARTY.md)

<div align="center">

**01 Gateway**　 / 　[02 Model runtime](https://github.com/Zykis1024/ModelShield-CPP)　 / 　[03 Build audit](https://github.com/Zykis1024/BinaryGuard)

</div>
