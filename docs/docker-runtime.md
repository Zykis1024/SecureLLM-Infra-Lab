# 本地运行与排错

本页以 Native 为例。Hybrid 使用[增强手册](docker-hybrid-image.md)，需另备 .venv-nemo 做宿主对照。批处理使用[离线评测手册](docker-evaluation-image.md)。旧版脚本原始测量保存在 artifacts/phase-3.3 下。

## 自动验收

启动 Docker Desktop，在项目根执行。主机 .venv 用来跑对照客户端和本机端点，服务镜像能独立运行。

```bash
uv sync --locked --no-build --python 3.12
./scripts/docker/check-environment.sh
./scripts/docker/build-native.sh
./scripts/docker/inspect-native.sh
./scripts/docker/test-native.sh
```

## 配置

下表均在应用构造或启动时读取，修改值需重新创建容器。脚本用子进程环境加 `-e 变量名`，不在命令行传值。只将第一项作为敏感材料处理。别把完整 inspect 输出、注册表或认证头复制到报告中。

|变量|类型、必需性与默认值|错误行为|
|---|---|---|
|SECURELLM_API_KEY_DIGESTS|必需，JSON 对象，合成身份到 SHA-256 十六进制摘要，无默认|缺失 auth_config_missing，空对象 auth_registry_empty，非法 auth_config_invalid|
|SECURELLM_RATE_LIMIT_REQUESTS|可选，整数 1 至 10000，默认 60|rate_limit_config_invalid|
|SECURELLM_RATE_LIMIT_WINDOW_SECONDS|可选，整数 1 至 86400，默认 60|rate_limit_config_invalid|
|SECURELLM_GUARDRAILS_MODE|可选，native 或 hybrid，默认 native|非法枚举 guardrails_mode_invalid，本镜像选 hybrid 报 nemo_dependency_missing|
|SECURELLM_GUARDRAILS_TIMEOUT_SECONDS|可选，有限浮点数，大于 0 且不超过 60，默认 2|guardrails_timeout_invalid|

注册表最多 128 个身份，身份数乘请求限额最多 100000。明文仅在客户端内存传递。Docker 管理员能读取容器环境，临时摘要不能替代生产秘密管理。

## 单次手动观察

以下为可选独立示例。先在已核验的本地 Desktop 上执行检查。只用合成身份，子 Shell 退出即清理。正式验收使用上面的自动脚本。

```bash
(
  set -eu
  export SECURELLM_API_KEY_DIGESTS="$(.venv/bin/python -c 'from tests.identities import Identities; from app.access.config import REGISTRY; print(Identities("local").settings()[REGISTRY])')"
  cid=$(docker run --pull=never -d -p 127.0.0.1::8000 --cpus 1 --memory 512m \
    -e SECURELLM_API_KEY_DIGESTS securellm-gateway:native)
  trap 'docker rm -f "$cid" >/dev/null' EXIT
  unset SECURELLM_API_KEY_DIGESTS
  docker port "$cid" 8000/tcp
  docker inspect --format '{{.Name}} {{.State.Status}} {{.State.Health.Status}}' "$cid"
  docker stats --no-stream "$cid"
  docker stop -t 10 "$cid"
)
```

run 合并 create 和 start。名称便于人读，ID 精确标识容器，镜像标签选定初始内容。宿主回环地址与容器回环分属不同网络空间。用 docker port 查地址，重启后重查。运行态先出现，HTTP 就绪和引擎 Healthy 要独立等待。探针只测 /health。默认 PID 1 为 Uvicorn 的 Python 进程，停止发送 SIGTERM，等到超时才会强制结束。stop 后可 start，restart 合并两步，rm 删除实例。进程内额度重置，日志可能跨重启保留。

## 故障定位

- 前置检查失败时检查 Desktop、Context 和 Buildx。只接受已确认的本机 Unix socket。不要改成远端环境尝试。
- 进程退出时只在本机查看 `docker logs --tail 20 "$cid"`，定位上述固定错误，避免发布原始日志。遇到 401 先确认客户端身份，429 按 Retry-After 等待。若 Running 但还未 Healthy，先看端口和 HTTP，再查健康状态。
- 自动脚本按唯一标签回收。引擎异常或强制中断后，以运行目录名代入 `docker container ls -a --filter label=lab.securellm.phase33=RUN_ID`，核实归属再移除。不要批量清空环境。

## Phase 3.4 · 容器运行验证

如需正式运行约束，使用 `./scripts/docker/runtime.sh compare native`。本页原始手动命令不自动套用加固参数。新结果按运行编号存入 artifacts/phase-3.4，字段含义见[配置管理](docker-runtime-configuration.md)。

## Phase 3.5 · Compose

独立运行以外可通过[项目启动器](docker-compose-lifecycle.md)管理两套实例。手动和验收项目分别持有生命周期。
