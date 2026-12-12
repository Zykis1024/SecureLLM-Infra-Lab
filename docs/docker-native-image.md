# Native 镜像交付说明

Native 指现有 Python 原生策略。应用接收文本、检查内容并由 Mock 回显最后一条处理过的用户消息。先稳定该路径，便于把未来 SDK 安装、启动和内存开销单独测量。Hybrid 还需 NeMo，现有宿主机可选环境不进入本镜像。

## 构建和核对

在干净分支、已启动的本机 ARM64 Docker Desktop 上执行。首次需访问官方基础镜像、Astral 和锁定包源。细节见[构建定义](dockerfile.md)。

```bash
./scripts/docker/build-native.sh
./scripts/docker/inspect-native.sh
./scripts/docker/test-native.sh
```

构建器使用 docker 驱动和 --load。脚本检查来源及变体标签冲突，先构建提交标签，检查通过后更新本机 native 别名。测试按已检查的镜像 ID 创建容器，禁止隐式拉取。当前两个标签是 `securellm-gateway:native` 和 `securellm-gateway:native-1f7af8325a65`。新提交复建会生成新标签。无 Registry 发布及发布摘要。

|本机 inspect|Python 基础|Native|
|---|---:|---:|
|文件层|4|9|
|字节|210791854|230455670|
|解释器|3.12.16|3.12.16|

增长 19663816 字节。大小取引擎 Size，层共享、实际新增磁盘占用、上传压缩体积需分别测量。阶段内没有清空缓存，未优化为多阶段镜像。

## 文件和进程

/app/.venv 提供 FastAPI 0.165.2、Pydantic 2.14.4、PyYAML 6.0.4、Uvicorn 0.56.0 及传递依赖。镜像检查在断网临时容器中导入模块、核验解释器、15 个包的清单、20 个 Python 文件和两份配置。pytest、Ruff、HTTPX、NeMo 均未进入运行环境。pyproject.toml 和 uv.lock 留在 /app。应用启动从 config/security.yaml 加载策略 1.0.0，创建不可变快照。

单 Worker 维持限流一致性。身份由运行时临时注入，健康探针访问内部回环，宿主只发布回环随机端口。验证后通过 stop 发送 TERM、检查关闭与端口、移除测试容器。见[运行手册](docker-runtime.md)与[实测清单](../experiments/phase-3.2/image-inspection.json)。
