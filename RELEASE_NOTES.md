# SecureLLM-Infra-Lab v0.1.0 · Initial Public Release

**2026-12-16** · [GitHub Release](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/tag/v0.1.0) · [Apache-2.0](LICENSE) · [中文](README.md) · [English](README.en.md)

一条消息发给大模型之前，哪些内容会被替换？请求被拒绝之后，模型还会产生费用吗？首个公开源码版本把这些问题做成可以在本机复现的实验。用三条合成消息观察网关如何处理请求，再沿着审计记录、评测数据和部署配置追踪每个决定。

This first public source release lets you trace a chat request through a FastAPI gateway, inspect what reaches the model and check how a policy change affects the response. Start with three synthetic messages on your own machine. No cloud account, GPU or Docker is required for the demo.

## 下载与校验 · Downloads

[ZIP](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/download/v0.1.0/SecureLLM-Infra-Lab-v0.1.0.zip) · [tar.gz](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/download/v0.1.0/SecureLLM-Infra-Lab-v0.1.0.tar.gz) · [SHA256SUMS](https://github.com/Zykis1024/SecureLLM-Infra-Lab/releases/download/v0.1.0/SHA256SUMS)

任选一个具名源码包，并将校验清单保存到同一目录。以下以 macOS 的 tar.gz 为例。Linux 可将 `shasum -a 256` 换成 `sha256sum`。清单只适用于上面两个具名附件。GitHub 自动生成的 Source code 压缩包可能具有不同的字节摘要。

Download either named archive and the checksum file. Verify the matching entry before extracting. The checksums apply only to the two named assets above. To reproduce the release with Git history, clone the tag instead.

```bash
grep '  SecureLLM-Infra-Lab-v0.1.0.tar.gz$' SHA256SUMS | shasum -a 256 -c - &&
tar -xzf SecureLLM-Infra-Lab-v0.1.0.tar.gz
```

```bash
git clone --branch v0.1.0 --single-branch https://github.com/Zykis1024/SecureLLM-Infra-Lab.git
```

## 首次运行 · Quick start

进入解压或克隆后的项目根目录，准备 Python 3.12 和 [uv](https://docs.astral.sh/uv/)。首次同步需要访问依赖源或已有完整缓存。Run from the project root with Python 3.12 and uv. Initial setup needs access to the dependencies or a populated cache.

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -B -m docs.demo.report
```

打开 `artifacts/demo/gateway.html` 检查以下结果。Open the local report and compare the model calls.

| 测试 / Case | HTTP | Mock 调用 / Calls | 结果 / Result |
| --- | --- | --- | --- |
| `hello` | 200 | 1 | 原样放行 · Allowed |
| `demo@example.com` | 200 | 1 | 模型看到 `[EMAIL]` · Masked before inference |
| `[DEMO_BLOCK]` | 403 | 0 | 调用前拒绝 · Blocked before inference |

## 主要能力 · Highlights

- **网关与策略 / Gateway and policies** — FastAPI 文本对话、按身份限流、双向检查与结构化审计。Compare Native rules and optional NVIDIA NeMo Guardrails on 60 labeled synthetic cases.
- **模型接入 / Inference** — 默认 Mock，可选 DeepSeek、预算预留和审核后 SSE。Cloud inference is opt-in. Content is buffered for review before streaming to the client.
- **交付与恢复 / Delivery** — 三个 Docker 构建目标、Compose、GitHub Actions 和独立制品核验。Rehearse upgrades and rollback locally with kind and Helm.
- **观测 / Observability** — Prometheus 指标、Grafana 看板和归档样本。Inspect latency, throughput and policy decisions against [recorded experiments](experiments/README.md).

## 使用边界 · Scope

仅发布源码、测试、合成数据、部署清单和文档。使用本机回环地址和合成输入。规则覆盖有限，限流按进程生效，预算使用本地账本。输入拦截可避免模型调用，输出拦截发生时云端可能已计费。

Source only. No hosted API, container images, weights or bundled dependencies are supplied. Use synthetic data on loopback. An explicitly selected cloud provider receives processed context and may charge for calls. Single-node experiments do not establish production availability. Use a Git checkout for workflows that inspect commit history.

[演示 / Demo](docs/demo/README.md) · [变更记录 / Changelog](CHANGELOG.md) · [第三方 / Third-party terms](THIRD_PARTY.md) · [私密反馈 / Private reporting](SECURITY.md)
