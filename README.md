<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/wordmark-dark.svg">
    <img width="470" src="docs/media/wordmark.svg" alt="SecureLLM-Infra-Lab">
  </picture>
</p>

<div align="center">

同一个对话接口，三种处理结果。用 FastAPI 网关观察模型收到了什么，以及哪些请求根本没有到达模型。

**[快速开始](#快速开始)**　 · 　[在线演示](https://zykis1024.github.io/SecureLLM-Infra-Lab/?lang=zh#gateway)　 · 　[文档](docs/README.md)　 · 　[English](README.en.md)

</div>

[![三条合成对话经过网关，放行、邮箱脱敏、拦截](docs/media/replay.gif)](https://zykis1024.github.io/SecureLLM-Infra-Lab/?lang=zh#gateway)

<div align="center">

[复现脚本](docs/demo/report.py)　 · 　[制作回放](docs/demo/record/README.md)　 · 　[![CI](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/workflows/ci.yml)

</div>

同样返回 `200`，`hello` 原样通过，`demo@example.com` 却变成了 `[EMAIL]`。教学标记 `[DEMO_BLOCK]` 则触发 `403`，模型调用次数为 **0**。[查看静态结果](docs/media/gateway.png)

## 快速开始

准备 **Python 3.12** 和 [uv](https://docs.astral.sh/uv/)，在仓库根目录运行以下两条命令。首次安装需要访问依赖源或已有完整缓存。演示可以离线运行，无需 Docker、GPU、模型权重或 API 密钥。

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -B -m docs.demo.report
```

打开 `artifacts/demo/gateway.html` 核对本次请求。另一份 `latency.html` 使用归档数据。[演示说明](docs/demo/README.md) · [本地排障](docs/troubleshooting.md)

## 再做两个实验

- **24 次并发请求会扣几次费？** 四个网关共享 [Redis 账本](docs/distributed-quota.md)，相同请求只有一次成功和一笔扣费。
- **谁能访问本地模型？** 通过 [ModelShield 接入指南](docs/modelshield.md)查看双向 TLS 和一次性请求授权。

## 延迟实测

![历史 Mock 实验的客户端 P95 延迟对比，按并发 1、4、8 分组，单位为毫秒](docs/media/latency.png)

Linux ARM64 上的短时 Mock 测试，4 个并发客户端下 Native 与 Hybrid 的 P95 分别为 **1.09 ms** 和 **1.68 ms**。该测试未计入真实模型推理。

[实验索引](experiments/README.md) · [架构与时序](docs/system-design.md) · [接口参考](REFERENCE.md) · [部署与边界](docs/tour.zh-CN.md)

默认演示只用合成数据。显式启用并选择 DeepSeek 会将处理后的上下文发往外部服务，可能产生费用。[v0.1.0 发行说明](RELEASE_NOTES.md)

---

[安全政策](SECURITY.md) · [贡献指南](CONTRIBUTING.md) · [Apache-2.0](LICENSE) · [第三方材料](THIRD_PARTY.md)

<div align="center">

**01 安全网关**　 / 　[02 模型加载](https://github.com/Zykis1024/ModelShield-CPP/blob/main/README.zh-CN.md)　 / 　[03 制品审计](https://github.com/Zykis1024/BinaryGuard/blob/main/README.zh-CN.md)

</div>
