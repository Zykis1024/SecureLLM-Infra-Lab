# 项目路线图

2026-12-12 · 本地验收和远程交付分别记录。只有对应证据已产生时才更新状态。

## GitHub 交付

|阶段|本地功能与测试|远程分支|PR|进入 main|正式发布|
|---|---|---|---|---|---|
|0–1|原生 Mock 通过|main · 67816bb|初始提交|是|否|
|2.1|44 项通过|feat/input-security · c2836a4|[#1](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/1) 开放|否|否|
|2.2|74 项通过|[feat/output-security](https://github.com/Zykis1024/SecureLLM-Infra-Lab/tree/feat/output-security) 已推送|[#2](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/2) 开放，目标 feat/input-security|否|否|
|2.3|150 项通过，真实 HTTP 和 Swagger 已验证|[feat/policy-audit](https://github.com/Zykis1024/SecureLLM-Infra-Lab/tree/feat/policy-audit) 已推送|[#3](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/3) 开放，目标 feat/output-security|否|否|
|2.4|238 项通过，真实 HTTP 并发和 Swagger 401 已验证|[feat/auth-rate-limit](https://github.com/Zykis1024/SecureLLM-Infra-Lab/tree/feat/auth-rate-limit) 已推送|[#4](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/4) 开放，目标 feat/policy-audit|否|否|
|2.5|默认 284、增强 301 项通过，IORails 双向规则与真实 HTTP 已验证|[feat/nemo-guardrails](https://github.com/Zykis1024/SecureLLM-Infra-Lab/tree/feat/nemo-guardrails) 已推送|[#5](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/5) 开放，目标 feat/auth-rate-limit|否|否|
|2.6|[实验 A](phase-2.6-report.md) 325 / 343 项通过，双轮复验一致|[feat/security-evaluation](https://github.com/Zykis1024/SecureLLM-Infra-Lab/tree/feat/security-evaluation) 已推送|[#6](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/6) 开放，目标 feat/nemo-guardrails|否|否|

上游 PR 合并后，需要依次复核输出、审计、访问控制和 NeMo 分支的 PR 目标与提交差异，必要时调整到 main 并重新验证。当前没有自动合并或发布步骤。

## 功能与验收依据

|阶段|状态|范围与证据|依赖或阻塞|
|---|---|---|---|
|0|原生检查通过，容器核验阻塞|[环境与规划](verification.md)|Docker 运行环境待准备|
|1|已实现且测试通过|[FastAPI、Mock 和测试基线](verification.md)|Python 3.12 与 uv|
|2.1|已实现且测试通过|[输入检查](phase-2.1-report.md)|依赖网关，PR 待审查|
|2.2|已实现且测试通过|[输出检查与双向验证](phase-2.2-report.md)|依赖输入分支|
|2.3|已实现且测试通过|[双向策略与审计，实测 HTTP 和 Swagger](phase-2.3-report.md)|依赖输出分支|
|2.4|已实现且测试通过|[认证与限流，真实 HTTP、并发和 Swagger 401](phase-2.4-report.md)|依赖策略与审计分支|
|2.5|已实现且测试通过|[默认 284 项，增强 301 项，真实 IORails、HTTP 和兼容性复验](phase-2.5-report.md)|依赖访问控制分支，增强环境可选|
|2.6|本地验收通过|[实验 A](phase-2.6-report.md) 60 条、两轮 240 次，325 / 343 项通过|既有规则与 Mock，下一步核验 Docker|
|3|规划中|Docker ARM64 镜像与 Compose 复现|容器环境未核验|
|4|规划中|CI/CD、检查失败与构建产物证据|可复现容器构建|
|5|规划中|kind 部署、健康探针、恢复与滚动更新|容器、kind 与 kubectl|
|6|规划中|监控与性能评测，保留真实指标|可运行服务与评测负载|
|7|规划中|本地推理与后端比较|模型许可、资源与兼容性核验|
|8|规划中|GitHub 发布、双语文档与复现报告|隐私、密钥、许可证检查和发布确认|

详细技术方案见[架构与实验规划](architecture.md)。实验 B 与 C 尚未开展。
