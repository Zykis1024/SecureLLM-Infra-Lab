![SecureLLM-Infra-Lab · LLM security gateway and cloud-native engineering lab](docs/media/securellm.svg)

[中文](README.md) · **English** · [Quick start](#quick-start) · [Architecture](docs/system-design.md) · [Experiments](experiments/README.md) · [Docs](docs/README.md)

**SecureLLM-Infra-Lab is a gateway that sits between an application and a language model.** Through one chat endpoint, it controls who can call the model, masks sensitive text, rejects messages that violate policy and checks replies before users see them.

Imagine building a support assistant. If a customer types an email address, does the model see it? What if the model generates a new address of its own? You can trace both cases locally, then run the same gateway in Docker and Kubernetes to see what happens during upgrades, scaling and recovery.

## What reaches the model?

All three requests below use `POST /v1/chat/completions`. The **Mock backend** echoes the last user message it receives, making the effect of input checks visible in the reply.

![Local run showing an unchanged greeting, a masked email address and a 403 with zero model calls](docs/media/gateway.png)

- **Allow** · `hello` comes back as `Mock: hello`. Both checks run and the gateway calls the model once.
- **Mask** · `demo@example.com` also returns `200`, but the model receives `[EMAIL]`. The status code alone hides that distinction.
- **Block** · The teaching marker `[DEMO_BLOCK]` triggers an input rule. The client gets `403` and the model receives **zero calls**.

[Demo source](docs/demo/report.py) · [Five-minute walkthrough](docs/demo/README.md) · [Request sequence](docs/system-design.md)

## Quick start

Install **Python 3.12** and [uv](https://docs.astral.sh/uv/). Run these commands at the repository root. The first sync needs a package index or a populated cache. The demo itself works offline without Docker, a GPU, model weights or a provider key.

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -B -m docs.demo.report
```

The script exercises the FastAPI route in process and checks the response, audit decisions and call count. Open the two local reports in a browser.

| File | What to look for |
| --- | --- |
| `artifacts/demo/gateway.html` | The three requests you just ran, with input decisions, model calls and replies. |
| `artifacts/demo/latency.html` | Latency percentiles recomputed from archived samples. This step does not start a new load test. |

<details>
<summary><strong>Inspect the request body or test a real loopback port</strong></summary>

This is the second synthetic request. The demo creates a temporary identity and supplies the authorization header.

```json
{
  "messages": [
    {"role": "user", "content": "demo@example.com"}
  ]
}
```

Look for `Mock: [EMAIL]` in `choices[0].message.content`. To test a real loopback connection on macOS, run `.venv/bin/python -m tests.live_access`. A persistent server needs a valid identity registry. The empty `.env.example` is a template.

[API and environment variables](REFERENCE.md) · [Authentication](docs/authentication.md) · [Troubleshooting](docs/troubleshooting.md)

</details>

## How the gateway handles a request

| Stage | What happens | Implementation |
| --- | --- | --- |
| ① Admission | Assign a request ID, validate the bearer credential and apply a sliding window per client. Failed authentication returns `401`. Exceeding the limit returns `429`. | [Request context](app/observability/request_context.py) · [Rate limiter](app/access/rate_limiter.py) |
| ② Input | Validate the message structure and apply the input policy to every submitted turn, including history. Only processed messages reach generation. | [Schemas](app/schemas.py) · [Input rules](app/security/input_guard.py) |
| ③ Generation | Use Mock by default. When DeepSeek is enabled and selected, reserve budget before the call and account for reported usage afterward. | [Adapters](app/adapters.py) · [Provider](app/deepseek.py) · [Ledger](app/budget.py) |
| ④ Output | Check the generated text, masking or rejecting it as needed. A failed check returns `503` and withholds the unreviewed text. | [Pipeline](app/security/pipeline.py) · [Output rules](app/security/output_guard.py) |
| ⑤ Observability | Correlate policy version, stage, action and duration by request ID. Audit events omit chat content and credentials. Prometheus can collect aggregate metrics. | [Audit events](docs/audit-logging.md) · [Metrics](app/observability/metrics.py) |

### Why one 403 can cost more than another

With `input_policy_blocked`, generation never starts. With `output_policy_blocked`, the prompt passed review but the model produced restricted content. A cloud provider **may already have charged for generation**.

The same distinction shapes streaming. The gateway buffers the complete cloud reply so it can check text spanning multiple chunks. Only then does it send server-sent events (SSE). Clients wait longer for the first visible text in exchange for a check of the whole answer before delivery. [Route implementation](app/factory.py) · [Cross-chunk test](docs/phase-7-report.md)

### Choose the checks and the backend independently

| Decision | Default | Optional |
| --- | --- | --- |
| **How to check text** | **Native** applies [configured rules](config/security.yaml) to allow, mask or block content. | **Hybrid** adds local NVIDIA NeMo Guardrails checks after Native processing. It can reject the processed last user turn or the final reply. |
| **How to generate a reply** | **Mock** echoes processed text for predictable local tests. | **DeepSeek** calls an external API and supports JSON and reviewed SSE. |

Keep Mock fixed and switch between Native and Hybrid to isolate what the extra checks change. Neither mode requires local model weights. [NeMo integration](docs/nemo-guardrails.md) · [Policy configuration](docs/policy-configuration.md)

> **Data and costs** · Enabling and selecting [DeepSeek](docs/deepseek.md) sends processed conversation history to a third party and may incur charges. Use only synthetic data approved for external processing. Masking rules can miss sensitive information.

## From a local process to a deployed service

Does the gateway behave the same way inside a container? Can it recover from a failed rollout? How much latency do the checks add? The lab includes experiments for each question.

| Capability | What the lab exercises | Guide |
| --- | --- | --- |
| **Docker and Compose** | Build three targets, `native`, `hybrid` and `evaluation`. Run both gateways side by side, compare container responses with the host and run evaluation separately. | [Fresh build](docs/docker-fresh-clone.md) · [Runtime controls](docs/docker-runtime-security.md) |
| **GitHub Actions** | Check the lockfile, Ruff and two Python environments. Build each image twice, run container integration and have an independent job download artifacts and verify their origin, digests and results. | [Workflow](.github/workflows/ci.yml) · [Evidence](docs/ci-artifacts-and-evidence.md) |
| **Delivery and rollback** | Rehearse approval, delivery and rollback with an isolated loopback registry. External image publication remains off. | [Delivery](docs/automated-delivery.md) · [Rollback](docs/rollback-runbook.md) |
| **Kubernetes and Helm** | Deploy both gateways to a local single-node kind cluster. Exercise Service routing, configuration changes, probes, rolling updates, recovery and CPU autoscaling. | [Workloads](docs/kubernetes-workloads.md) · [Cluster lab](docs/kubernetes-platform.md) |
| **Prometheus and Grafana** | Collect latency, request counts, errors and policy actions. Reconcile dashboard queries with client samples and observe alerts firing and resolving. | [Dashboards and sampling](docs/observability.md) |

Hosted CI verifies code, images, containers and delivery evidence. Full cluster, monitoring and simulated provider exercises run separately on a compatible local host. [Architecture and sequence diagrams](docs/system-design.md) · [Design decisions](docs/architecture.md)

## Three questions the experiments answer

### 1. Which decisions changed with NeMo?

On **60 synthetic cases** with shared labels, Native matched **50/60** and Hybrid matched **60/60**. All ten differences came from dedicated NeMo teaching markers, five on input and five on output. Both modes agreed on the other 50. This measures coverage of those rules and cannot establish real-world detection rates.

[Dataset](datasets/security/v1/README.md) · [Case-by-case comparison](experiments/phase-2.6/comparison.csv) · [Evaluation report](docs/phase-2.6-report.md)

### 2. How much latency did the extra checks add?

![Client P95 latency in milliseconds for two Mock gateways with 1, 4 and 8 concurrent workers](docs/media/latency.png)

With four client workers in this short Linux ARM64 run, Native recorded a P95 of **1.0938 ms** and Hybrid **1.6837 ms**, a difference of about **0.59 ms**. Roughly 95% of requests finished within the respective P95. All 1,440 timed requests across two modes and three concurrency levels used Mock. These results cannot predict model inference speed.

[Method and percentiles](docs/phase-6-report.md) · [Raw samples](experiments/phase-6/preview.json) · [Calculation](scripts/ops/obs_record.py)

### 3. Could clients still get a response during recovery?

In a single-node kind run, health traffic drove Native replicas through **1 → 2 → 3 → 2 → 1**. Separate sampling covered upgrades, explicit rollback, an unready candidate, automatic recovery and replacement of one Pod. The client observed no failures in **303 requests**, including 45 chats. Short interruptions between samples remain possible. The experiment did not exercise multi-node failover.

[Cluster results](docs/phase-5.7-report.md) · [Snapshot and verification](experiments/phase-5.7/README.md) · [Rollout guide](docs/kubernetes-reliability.md)

<details>
<summary><strong>More evidence and local verification commands</strong></summary>

- The [Phase 8.1 baseline](docs/phase-8.1-report.md) recorded 1,437 passing tests in the default environment and 1,455 in the enhanced environment. The suites overlap. Counts refer to the [recorded revision](experiments/phase-8.1/measurements.json).
- The [cloud protocol record](docs/phase-7-report.md) includes two live Flash calls, one each for JSON and reviewed SSE. Routine regression tests use a fixture. Two calls cannot support a performance comparison.
- With Python 3.12 and uv available, choose the checks below. Full container and cluster runs have additional [prerequisites](REFERENCE.md).

```bash
make setup-all           # Prepare the default and NeMo environments
make ci-evaluation       # Validate data and repeat the paired evaluation
make test-deepseek       # Test protocol and budget with a fixture
make test-observability  # Verify metrics from archived samples
```

</details>

## Explore the repository

Most detailed guides are in Chinese.

- **Code** · [App factory](app/factory.py) · [Policy pipeline](app/security/pipeline.py) · [Evaluation](evaluation/) · [Deployment manifests](deploy/)
- **Development** · [Contributing](CONTRIBUTING.md) · [Quality gates](docs/python-quality-gates.md) · [Experiment index](experiments/README.md) · [Changelog](CHANGELOG.md)
- **Background** · [Roadmap](docs/roadmap.md) · [Walkthrough](docs/project-brief.md) · [AI-assisted development log](docs/ai-development-log.md)

**Scope** · Version `0.1.0` is unreleased. This repository is private and a project license is pending. Use synthetic data on loopback only. Rate limiting is per process, the budget ledger is local and audit writes are best effort. Global quotas, durable audit storage and production availability require further design and validation.

[Usage boundaries](SECURITY.md) · [Draft release notes](RELEASE_NOTES.md) · [Third-party inventory](THIRD_PARTY.md) · [Privacy](docs/release/privacy.md) · [Release checklist](docs/release/README.md)
