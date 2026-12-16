# SecureLLM-Infra-Lab

[中文](README.md) · **English**　|　[Docs](docs/README.md) · [Architecture](docs/system-design.md) · [Demo](docs/demo/README.md) · [Evidence](experiments/README.md)

A **local LLM gateway and cloud-native engineering lab**. Follow a chat request through admission, input processing, model selection and output review. Then verify how the same application is built, exercised in containers and observed during a cluster rehearsal.

**Python 3.12 · FastAPI · NeMo Guardrails · Docker · Kubernetes · Prometheus · Grafana**

Version `0.1.0` is unreleased. This repository is private. A project license has yet to be selected. See the [draft release notes](RELEASE_NOTES.md) and [usage boundaries](SECURITY.md). Most detailed guides are in Chinese.

## Run three requests

Install Python 3.12 and [uv](https://docs.astral.sh/uv/). Run these commands at the repository root. Initial dependency sync needs a package index or a populated cache. The demo itself runs offline without Docker, a GPU, model weights or a provider key.

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -B -m docs.demo.report
```

Open the generated `artifacts/demo/gateway.html` locally. The demo sends synthetic messages through the FastAPI route in process. It verifies audit decisions, responses and calls to the Mock adapter. The second request masks a sample address. The third stops before generation.

![Local demo showing two 200 responses and one 403 with zero model calls](docs/media/gateway.png)

For a real loopback check on macOS, run `.venv/bin/python -m tests.live_access`. A persistent server needs a valid access registry. The empty `.env.example` is a template. [API reference](REFERENCE.md) · [Reproduce the screenshots](docs/demo/README.md)

## From request to delivery

```mermaid
flowchart LR
    A[Client] --> B["FastAPI<br/>Auth and limits"]
    B --> C["Input checks<br/>Native / Hybrid"]
    C --> D{Backend}
    D --> E[Default Mock]
    D --> F[Optional DeepSeek]
    E --> G["Output checks<br/>Native / Hybrid"]
    F --> G
    G --> H["JSON<br/>Reviewed SSE"]
```

- **Policy engine** — Native runs configured rules. Hybrid adds local NeMo checks. Both support Mock. A rejection or a failed check stops processing.
- **Model backend** — Mock echoes the processed text by default. Explicitly enabling and selecting [DeepSeek](docs/deepseek.md) sends reviewed context to an external provider and may incur charges. Cloud SSE is buffered and reframed after the complete reply passes review.
- **Deployment** — GitHub Actions checks Python, three image targets and container integration, then downloads and verifies evidence independently. Full Kubernetes, monitoring and simulated provider checks run on a compatible local host.

[System and request diagrams](docs/system-design.md) · [Design decisions](docs/architecture.md) · [Delivery and rollback](docs/automated-delivery.md)

## What the experiments establish

|Question|Recorded result|Evidence|
|---|---|---|
|How do the engines differ?|Native 50/60 and Hybrid 60/60 on shared synthetic labels. Dedicated teaching markers account for the difference.|[Paired evaluation](experiments/phase-2.6/README.md)|
|What passed acceptance?|Phase 8.1 recorded 1,437 default and 1,455 enhanced tests. The suites overlap. Matched builds check both layers and image IDs.|[Measurements](experiments/phase-8.1/measurements.json) · [Method](docs/phase-8.1-report.md)|
|How does the cluster recover?|Single-node kind exercised rolling updates, rollback and CPU scaling under health requests.|[Cluster record](experiments/phase-5.7/README.md)|
|How much latency was observed?|1,440 timed Mock requests across two modes and three concurrency levels.|[Method and data](docs/phase-6-report.md)|
|Did the cloud path run?|Two historical Flash calls checked JSON and reviewed SSE. Routine tests use a fixture.|[Protocol and usage](docs/phase-7-report.md)|

Synthetic labels cannot establish real-world detection quality. Mock throughput cannot predict inference capacity. Use synthetic data on loopback only. Rate limiting is process-local, budget accounting is local and audit writes are best effort.

## Explore

|Goal|Start here|
|---|---|
|Read the code|[App factory](app/factory.py) · [Access](app/access/) · [Policy pipeline](app/security/pipeline.py) · [Telemetry](app/observability/)|
|Run tests|[Contributing](CONTRIBUTING.md) · [Python gates](docs/python-quality-gates.md) · [CI evidence](docs/ci-artifacts-and-evidence.md)|
|Deploy locally|[Docker](REFERENCE.md) · [Kubernetes](docs/kubernetes-platform.md) · [Monitoring](docs/observability.md)|
|Study the project|[Roadmap](docs/roadmap.md) · [Engineering walkthrough](docs/project-brief.md) · [AI development log](docs/ai-development-log.md)|
|Review the release|[Third-party inventory](THIRD_PARTY.md) · [Privacy](docs/release/privacy.md) · [Checklist](docs/release/README.md) · [Changelog](CHANGELOG.md)|
