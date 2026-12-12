# Native 镜像交付说明

Native 指现有 Python 原生策略。应用接收文本、检查内容并由 Mock 回显最后一条处理过的用户消息。该路径为增强模式提供同机对照。Hybrid 还需 NeMo，现有宿主机可选环境不进入本镜像。

## 构建和核对

在干净分支、已启动的本机 ARM64 Docker Desktop 上执行。首次需访问官方基础镜像、Astral 和锁定包源。细节见[构建定义](dockerfile.md)。

```bash
./scripts/docker/build-native.sh
./scripts/docker/inspect-native.sh
./scripts/docker/test-native.sh
```

[多阶段构建器](docker-multi-stage-build.md)使用 docker 驱动和 --load。通过临时标签核验后才更新 native 别名。本次固定标签为 securellm-gateway:native-dba0d2236f6a，历史标签 native-1f7af8325a65 仍保留。没有 Registry 发布。详见[体积实验](docker-image-optimization.md)。

|本机 inspect|Python 基础|Native|
|---|---:|---:|
|文件层|4|8|
|字节|210791854|230238349|
|解释器|3.12.16|3.12.16|

## 文件和进程

/app/.venv 提供 FastAPI 0.165.2、Pydantic 2.14.4、PyYAML 6.0.4、Uvicorn 0.56.0 及传递依赖。镜像检查在断网临时容器中导入模块、核验解释器、15 个包的清单、20 个 Python 文件和两份配置。pytest、Ruff、HTTPX、NeMo 均未进入运行环境。pyproject.toml 和 uv.lock 仅在安装阶段使用。应用启动从 config/security.yaml 加载策略 1.0.0，创建不可变快照。

单 Worker 维持限流一致性。身份由运行时临时注入，健康探针访问内部回环，宿主只发布回环随机端口。验证后通过 stop 发送 TERM、检查关闭与端口、移除测试容器。见[运行手册](docker-runtime.md)与[实测清单](../experiments/phase-3.3/dependency-comparison.json)。

## Phase 3.4 · 容器运行验证

`./scripts/docker/runtime.sh test native` 使用原始固定镜像验证只读根和临时目录。两轮各 22 项。缺少 NeMo 时如果指定增强模式，预期拒绝启动。详见[启动记录](../experiments/phase-3.4/native-validation.json)。

## Phase 3.5 · Compose

[Native 服务](docker-compose-profiles.md)固定历史标签并通过实际 ID 复核。内部 8000 由动态回环端口映射。
