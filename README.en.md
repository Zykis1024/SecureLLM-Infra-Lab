![SecureLLM-Infra-Lab · LLM security gateway and cloud-native engineering lab](docs/media/securellm.svg)

<div align="center">

[简体中文](README.md)　**English**　 · 　**[Quick start](#quick-start)**　 · 　[Features](#features)　 · 　[Results](#results)　 · 　[Docs](docs/README.md)　 [![CI](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/workflows/ci.yml)

</div>

**SecureLLM-Infra-Lab** is a FastAPI gateway for LLM applications. It checks identity and budgets, masks sensitive input and reviews the reply before it reaches the client.

## What reaches the model?

Two requests return `200`. Only one reaches the model unchanged. Send three messages to `POST /v1/chat/completions` and compare the inputs with the local Mock backend’s replies.

![Local run showing an unchanged greeting, a masked email address and a 403 with zero model calls](docs/media/gateway.png)

<details>
<summary><strong>Read the three outcomes in plain text</strong></summary>

- **Allow** · `hello` comes back as `Mock: hello`. Both checks run and the gateway calls the model once.
- **Mask** · `demo@example.com` also returns `200`, but the model receives `[EMAIL]`. The status code alone hides that distinction.
- **Block** · The teaching marker `[DEMO_BLOCK]` triggers an input rule. The client gets `403` and the model receives **zero calls**.

[Demo source](docs/demo/report.py) · [Five-minute walkthrough](docs/demo/README.md) · [Request sequence](docs/system-design.md)

</details>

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

## Features

| Question | What you can do | Key components |
| --- | --- | --- |
| [How do clients connect?](#model-serving) | Use a single chat API, switch backends, call a cloud model and deliver reviewed responses in chunks. | FastAPI, HTTPX, DeepSeek |
| [Who can call the model and what gets through?](#access-and-content-controls) | Authenticate callers, limit requests per client and check both messages and replies. | API keys, Native, NeMo Guardrails |
| [What keeps usage in check?](#usage-and-resources) | Track tokens by category, reserve and settle costs, and set CPU and memory budgets. | SQLite, Redis, Kubernetes |
| [How do you deploy and recover?](#build-and-deployment) | Build three images, run services together, verify changes in CI and rehearse cluster recovery. | Docker, GitHub Actions, Helm, HPA |
| [What explains a rejection or slowdown?](#audit-and-monitoring) | Trace decisions per request, monitor trends, check alerts and compare measured latency. | JSON Lines, Prometheus, Grafana |
| [Did a new rule help?](#automated-evaluation) | Compare two modes on the same cases and verify decisions, returned text and model calls. | pytest, evaluation runner, versioned cases |

[Five-minute walkthrough](docs/demo/README.md) · [Architecture and request sequence](docs/system-design.md) · [API and commands](REFERENCE.md) · [Experiments](experiments/README.md) · [Docs](docs/README.md)

| Question | Experiment | What to verify |
| --- | --- | --- |
| Does the model receive the email address? | [Three chat requests](#what-reaches-the-model) | Compare status, model input and call count. |
| Do 24 concurrent retries lead to duplicate charges? | [Redis accounting](docs/distributed-quota.md) | Across four replicas, check for one success, 23 duplicate denials and one charge. |
| How do gateways and local inference replicas authenticate? | [ModelShield integration](docs/modelshield.md) | In consensus mode, inspect mutual TLS and a one-use grant bound to the selected replica and request body. |

[Study the three projects](docs/three-projects.md) · [Shared quota drill](.github/workflows/shared-quota.yml) · [Cross-host recovery](.github/workflows/node-recovery.yml)

Only enabling and selecting DeepSeek sends processed context to an external provider and may incur charges.

<details>
<summary><strong>Model APIs, content controls and shared budgets</strong></summary>

## Model serving

Clients need one chat endpoint. FastAPI accepts the request and Pydantic validates the messages. The gateway sends processed context to the selected backend and returns the reviewed reply. This API supports text conversations with one completion per request.

| Method and path | Purpose | Behavior |
| --- | --- | --- |
| `POST /v1/chat/completions` | Send the current turn and relevant history. | Requires a bearer credential. Supply 1–32 messages ending with a user turn. |
| `GET /health` | Check that the process responds. | A successful response says nothing about chat authentication, policies or provider availability. |
| `GET /docs` | Inspect parameters and response schemas in Swagger UI. | Trying chat from the UI still requires authentication. |
| `GET /openapi.json` | Retrieve the instance's machine-readable API description. | Check the model names and options supported by this instance. |
| `GET /metrics` | Expose metrics to Prometheus. | Registered only with `SECURELLM_METRICS=1`. Restrict collection to trusted networks. |

### Backends and response formats

| Backend | When to use it | Response and billing |
| --- | --- | --- |
| **Mock** | First run, policy debugging and regression tests. The default when no model is specified. | Echoes the last processed user message as JSON. No provider calls. |
| **Provider fixture** | Reproduce upstream rate limits, response chunks and usage accounting in Compose or kind. | An isolated service simulates the protocol without real credentials. |
| **[ModelShield](docs/modelshield.md)** | Enable the local adapter and select `modelshield-local` for verified GGUF inference. | Non-streaming JSON. Local failures never trigger cloud fallback. |
| **DeepSeek** | The server configures one cloud model and the client selects it explicitly. The recorded live tests used Flash. | JSON or reviewed SSE. Context leaves the machine and calls can incur charges. |

**What if the provider stops responding?** The gateway limits concurrent upstream requests, enforces timeouts and pauses new calls after repeated failures. The regular service retries once only if connection establishment fails. A read timeout after sending leaves the result uncertain. Replaying the request could incur a second charge. [Failure and recovery tests](tests/test_deepseek.py)

**Why does streaming wait?** Text that needs masking can span two chunks. The gateway buffers the complete reply, reviews it, then delivers it as server-sent events (SSE). This allows a full check before the first chunk reaches the user. Clients cannot read text as the provider generates it. Measure time to the first upstream chunk separately from time to the first visible text.

[Model interface](app/adapters.py) · [Request constraints](app/schemas.py) · [Provider guide](docs/deepseek.md) · [Streaming protocol](app/deepseek_protocol.py) · [Fixture](scripts/ops/deepseek_fixture.py)

## Access and content controls

A request can stop before the model runs or after it generates an answer. Follow the stages below to find where each decision happens.

| Stage | Behavior | Source |
| --- | --- | --- |
| ① Authentication | Assign a request ID and identify the caller from the API key. Failed authentication returns `401`. | [Request context](app/observability/request_context.py) · [Authentication](app/access/authentication.py) |
| ② Rate limiting | Keep a sliding window per identity. The default admits up to 60 requests in the last 60 seconds. Excess traffic receives `429`. | [Sliding window](app/access/rate_limiter.py) |
| ③ Input review | Validate the payload and inspect every submitted message, including prior turns. Allow, mask or reject according to policy. | [Input checks](app/security/input_guard.py) |
| ④ Generation | Pass only reviewed messages to the model. The cloud path also checks budget and availability. | [Route](app/factory.py) · [Provider](app/deepseek.py) |
| ⑤ Output review | Apply the output rules to newly generated text. If a check fails, return `503` and withhold the unreviewed reply. | [Output checks](app/security/output_guard.py) · [Pipeline](app/security/pipeline.py) |

### Why one 403 can cost more than another

| What happened | Error code | Did generation happen? |
| --- | --- | --- |
| The input matched a blocking rule. | `input_policy_blocked` | No. The request stopped at the gateway. |
| The prompt passed review but the model produced restricted content. | `output_policy_blocked` | Yes. The provider may charge even when the user never sees the answer. |

**How can you test output masking on its own?** Ask for sample contact details without including an address in the prompt. Have a test backend generate `demo@example.com`. If the client receives `[EMAIL]`, you can attribute the change to output review. An echo alone cannot distinguish the two checks. [Output tests](tests/test_output_guard.py) · [Cross-chunk review experiment](docs/phase-7-report.md)

### Native and Hybrid modes

- **Native** applies [versioned policy](config/security.yaml) and [built-in rules](app/security/policies.py) to `ALLOW`, `MASK` or `BLOCK`. Blocking takes precedence over masking.
- **Hybrid** keeps Native processing and adds local [NVIDIA NeMo Guardrails](docs/nemo-guardrails.md) checks. NeMo can reject the last processed user turn or the final reply. The selected model backend handles generation.
- **Choose the mode and the backend independently.** Keep Mock fixed and switch modes to compare the behavior and latency of the extra checks.

> **Rule coverage** · The examples cover specific address patterns at `example.com`, `example.org` and `example.net` plus synthetic customer and private IDs in defined formats. Use synthetic data only. Real personal information can fall outside these patterns. Only send data approved for external processing to a provider.

<details>
<summary><strong>Where should I look when the API returns an error?</strong></summary>

| Symptom | Check first |
| --- | --- |
| `401` or `429` | Verify the [client identity](docs/authentication.md) and [request window](docs/rate-limiting.md). |
| `400` or `422` | Check JSON, message roles, length, model selection and streaming options. Mock does not accept `stream: true`. |
| `403` | Look at `error.code` and the audit stage to distinguish input and output decisions. |
| `502`, `503` or `504` | Distinguish backend errors, unavailable checks, budget limits, provider availability and timeouts. Reconcile uncertain usage before sending another paid request. |

</details>

## Usage and resources

Two clients can send ten requests each and incur very different costs if one includes long conversations. The lab handles request frequency, model usage and compute resources separately.

| Resource | Mechanism | Scope |
| --- | --- | --- |
| Requests | Record admission times per identity. A later policy rejection still consumes a slot in the window. | The default is per process. Redis mode shares one window across replicas. |
| Tokens and cost | Separate cached input, uncached input and output. Estimate cost using the project's recorded rates. | The provider's bill determines actual charges. Local estimates cannot guarantee a hard cap on the bill. |
| Concurrent spending | Reserve funds using local SQLite or shared Redis before calling the provider. Settle reported usage, release known unsent or rejected calls and retain uncertain reservations for review. | Reservations coordinate within the same ledger. Other databases, devices and clients have independent spending. |
| CPU and memory | Set Pod requests and limits, namespace defaults and quotas. Scale replicas by CPU utilization using HPA. | Local settings demonstrate control behavior. Production capacity needs separate measurement. |

[Budget code](app/budget.py) · [Accounting and failures](docs/deepseek.md) · [Resource quotas](deploy/kubernetes/autoscaling/budget.yaml) · [Scaling policy](deploy/helm/securellm/templates/hpa.yaml)

</details>

<details>
<summary><strong>Deployment, monitoring and automated evaluation</strong></summary>

## Build and deployment

After a rule change, the lab checks application behavior, image contents and running services separately.

| Step | What the lab checks | Entry point |
| --- | --- | --- |
| Docker packaging | Build three targets, `native` for the base gateway, `hybrid` for enhanced checks and `evaluation` for offline scoring. Check runtime identity, filesystem and resource constraints. | [Dockerfile](Dockerfile) · [Runtime controls](docs/docker-runtime-security.md) |
| Compose integration | Run both gateways side by side, verify responses from a client and run evaluation as a separate task. | [Services](compose.yaml) · [Fresh build](docs/docker-fresh-clone.md) |
| GitHub Actions | Check the lockfile, Ruff and both Python environments. Build each image twice, test containers, then independently download artifacts and verify the commit, digests and observed results. | [CI workflow](.github/workflows/ci.yml) · [Evidence](docs/ci-artifacts-and-evidence.md) |
| Delivery and rollback | Rehearse approval, versioned delivery and rollback with an isolated loopback registry. External image publication remains off. | [Delivery](docs/automated-delivery.md) · [Rollback](docs/rollback-runbook.md) |
| Kubernetes | Exercise service discovery, configuration changes, rolling upgrades, recovery from an unready release, Pod replacement and CPU autoscaling in a single-node kind cluster. | [Workloads](docs/kubernetes-workloads.md) · [Cluster lab](docs/kubernetes-platform.md) |

**Hosted CI and the local cluster run separate checks.** GitHub Actions verifies code, images and delivery evidence. Full kind, monitoring and provider fixture experiments run on a compatible local host. A merge does not deploy to the developer's cluster.

<details>
<summary><strong>How Kubernetes components work together</strong></summary>

- **Workloads** · kind runs nodes inside Docker. A Deployment manages updates and ReplicaSets, which maintain the desired Pod count. Startup, liveness and readiness probes cover initialization, process health and eligibility for traffic.
- **Routing** · A test client reaches gateways through Services and cluster DNS. A separate path uses Traefik and Ingress for host-based routing, with NetworkPolicy restricting direct access. [Routing manifests](deploy/helm/securellm/templates/routing.yaml)
- **Configuration** · Namespaces separate lab resources. ConfigMaps hold ordinary settings and Secret references point to temporary identities. Kustomize combines base, mode and environment layers. Helm manages installs, upgrades and rollback. [Overlays](deploy/kubernetes/overlays/) · [Helm chart](deploy/helm/securellm/)
- **Scaling** · Metrics Server supplies resource data to HPA. Native uses a CPU request of 100m and a target of 30%, about 30m per replica. The experiment allows 1–3 replicas.

</details>

## Audit and monitoring

“The assistant stopped replying” can describe several different situations. Start with the observation that matches the question.

| Question | Evidence | How to read it |
| --- | --- | --- |
| Where did one request stop? | [JSON Lines audit events](docs/audit-logging.md) | Use the response's `X-Request-ID` to correlate authentication results, policy version, stage, action and duration. Events omit chat content and credentials. |
| Are failures increasing? | [Prometheus configuration](deploy/observability/prometheus.yml) and [alert rules](deploy/observability/rules.yml) | Compare chat counts, 4xx, 5xx and policy hits. One request can trigger several decisions, so hit counts and request counts can differ. |
| Which mode slowed under load? | [Grafana dashboard](deploy/observability/dashboard.json) and [probe](scripts/ops/obs_probe.py) | Hold client concurrency constant. Compare P95, throughput, in-flight requests, CPU and resident memory, then check the raw samples. |

The dashboard estimates P95 from server histograms over a time window. The client ranks individual durations that include transport and response reads. Subtracting these percentiles cannot isolate network cost. [Dashboard and sampling guide](docs/observability.md) · [Metrics implementation](app/observability/metrics.py)

## Automated evaluation

Before adopting a new rule, how can you tell whether it catches the intended cases while leaving ordinary requests alone?

1. **Define expected outcomes.** The [synthetic dataset](datasets/security/v1/README.md) has 20 cases each for allow, mask and block. Each group includes ten input and ten output cases. Every case has an ID and expected action.
2. **Run both modes on the same cases.** The [runner](evaluation/runner.py) records HTTP status, decisions and model calls through the application interface. Masking tests also check the complete text to catch unintended changes to surrounding content.
3. **Score two separate questions.** A contract check asks whether each mode follows its own specification. Shared labels ask how both modes perform against the same requirement. Both modes can pass their contracts yet score differently.
4. **Inspect the differences.** The [scoring module](evaluation/metrics.py) computes confusion matrices, accuracy, precision, recall, F1 and exact text matches for masking. Follow a case ID into the [discrepancy list](experiments/phase-2.6/discrepancies.csv) to see which requests changed the score.

</details>

## Technology

| Layer | Components | Role in this repository |
| --- | --- | --- |
| HTTP service | Python 3.12, FastAPI, Uvicorn, Pydantic, HTTPX | Serve asynchronous requests, validate JSON and exercise the API in process or over a network. |
| AI safety and inference | Native rules, NVIDIA NeMo Guardrails, Mock, ModelShield, DeepSeek, SSE | Choose checking and generation independently, then deliver reviewed text. |
| Configuration and state | YAML, JSON Lines, SQLite, Redis, etcd | Track policies, audit events and budgets. Optional etcd coordinates release state across gateways. |
| Development | uv, Ruff, pytest, GNU Make, Bash | Lock dependencies, lint, run tests and expose repeatable commands. |
| Images and delivery | Docker, Buildx, BuildKit, Compose, Git, GitHub Actions, SHA-256 | Build images, reuse caches, test services and link source revisions to artifact digests. |
| Cluster and routing | Kubernetes, kind, Kustomize, Helm, Traefik, Metrics Server, HPA | Manage nodes, layered configuration, releases, internal routing and replica counts. |
| Telemetry | Prometheus, PromQL, Grafana | Collect metrics, query trends and inspect load and alert recovery. |

[System architecture](docs/system-design.md) · [Design decisions](docs/architecture.md) · [Compatibility matrix](docs/platform-compatibility-matrix.md)

<details>
<summary><strong>View the full architecture and request sequence diagrams</strong></summary>

![System architecture linking the gateway, evaluation, delivery, cluster and monitoring](docs/media/architecture.png)

![Request sequence showing input and output rejection, budget reservation and generation](docs/media/lifecycle.png)

</details>

## Results

### Sharing a ledger across four gateways

The default uses per-process rate limits and local SQLite budgets. In [Redis mode](docs/distributed-quota.md), replicas share windows by identity and budgets by provider account. Billable calls require an `Idempotency-Key`. If Redis becomes unavailable, the gateway rejects requests while liveness checks remain available.

- The [four-replica drill](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/50728328158) terminates the primary after replication confirmation and a write pause. The controller fences the old instance, checks replica progress and switches routing. Dispatched requests with unknown outcomes remain pending for reconciliation.
- In the [cross-host drill](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/50728328244), AMD64 and ARM64 runners each handle a separate synthetic account. A third host restores 72 admissions per account and completes 24 more. This tests cold recovery. Live multi-writer replication and partition arbitration remain outside its scope.

### Pickup secret or ordinary reference number

An [offline classifier](evaluation/local_intent.py) uses the previous turn and current message to classify a six-digit field. On [14 synthetic bilingual holdout pairs](experiments/intent/metrics.json), keyword rules produced three misses and two false positives. The classifier produced zero misses and one false positive. The sample is small and has no independent blind evaluation. The classifier stays outside the live request path. [Replay and limitations](docs/local-intent.md)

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

## Source map

Most detailed guides are in Chinese.

| Start here | What to follow |
| --- | --- |
| [`app/main.py`](app/main.py) → [`app/factory.py`](app/factory.py) | Follow the Uvicorn entry point to the app factory, middleware, chat route and error responses. |
| [Quotas](app/access/shared.py) · [Transactions](app/access/transactions.py) · [Ledger review](app/access/ledger.py) | Trace a reservation through dispatch, settlement, expiry and reconciliation. |
| [Adapter](app/modelshield.py) · [Replica pool](app/replica_pool.py) · [Coordination](app/distributed.py) | Follow a grant to [ModelShield-CPP](https://github.com/Zykis1024/ModelShield-CPP), then see which executables [BinaryGuard](https://github.com/Zykis1024/BinaryGuard) checks before release. |
| [`app/access/`](app/access/) · [`app/security/`](app/security/) · [`config/`](config/) | Use the [policy guide](docs/policy-configuration.md) to trace identity, admission windows and content rules. |
| [`app/observability/`](app/observability/) · [`deploy/observability/`](deploy/observability/) | Follow a Python counter through collection, alerting and dashboard queries. |
| [`datasets/`](datasets/) · [`evaluation/`](evaluation/) · [`experiments/`](experiments/) | Trace labels into scoring code, then inspect the recorded revision, observations and report. |
| [`tests/`](tests/) · [`integration/`](integration/) | Compare the default regression suite, simulated providers and real NeMo SDK tests. |
| [`Makefile`](Makefile) · [`scripts/docker/`](scripts/docker/) · [`scripts/ops/`](scripts/ops/) | Trace a command through preparation, build, verification, rollback and cleanup. |
| [`deploy/`](deploy/) · [`.github/workflows/`](.github/workflows/) | Compare local deployment manifests with hosted CI workflows. |

## Scope

| Demonstrated here | Requires further work or validation |
| --- | --- |
| A text chat API, local Mock, simulated provider and DeepSeek Flash protocol checks | End-user chat application, local GPU inference, model training and optimization |
| Synthetic policy checks, shared Redis limits and budgets, cold recovery of independent accounts | Real-traffic performance, live cross-host replication, partition arbitration and durable audit storage |
| Container integration, isolated delivery rehearsals, single-node scaling and recovery | External publication, automatic production deployment, multi-node failover and production availability commitments |

Source version `v0.1.0`. Project-authored code, documentation, illustrations and synthetic examples use [Apache-2.0](LICENSE). [Third-party materials](THIRD_PARTY.md) retain their own terms. Use synthetic data on loopback only. Keep credentials, real conversations and unreviewed logs out of this repository.

[Contributing](CONTRIBUTING.md) · [Quality gates](docs/python-quality-gates.md) · [Roadmap](docs/roadmap.md) · [Walkthrough](docs/project-brief.md) · [AI-assisted development log](docs/ai-development-log.md) · [Changelog](CHANGELOG.md)

[Usage boundaries](SECURITY.md) · [Release notes](RELEASE_NOTES.md) · [Third-party inventory](THIRD_PARTY.md) · [Privacy](docs/release/privacy.md) · [Release checklist](docs/release/README.md)

[Learning center](docs/learning-center.md) · [Community conduct](CODE_OF_CONDUCT.md) · [Study the three projects](docs/three-projects.md)

**[v0.1.0 · Initial public release archive](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/tag/v0.1.0)** · [ZIP](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/download/v0.1.0/SecureLLM-Infra-Lab-v0.1.0.zip) · [tar.gz](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/download/v0.1.0/SecureLLM-Infra-Lab-v0.1.0.tar.gz) · [SHA256SUMS](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/download/v0.1.0/SHA256SUMS)

---

<div align="center">

**01 Gateway**　 / 　[02 Model runtime](https://github.com/Zykis1024/ModelShield-CPP)　 / 　[03 Build audit](https://github.com/Zykis1024/BinaryGuard)

</div>
