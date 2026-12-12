# Docker 验证手册

目标是在接入业务镜像前验证本机运行环境。前提见[安装与排错](docker-environment.md)。在项目根目录执行以下命令，另一次可从仓库外通过脚本绝对路径启动。

```bash
for f in scripts/docker/*.sh; do bash -n "$f" || exit 1; done
.venv/bin/python -m pytest -q -W error tests/test_docker_tools.py
./scripts/docker/check-environment.sh
./scripts/docker/smoke-test.sh
```

[脚本入口](../scripts/docker/)固定本机 Context，限制 CLI 调用时长。普通命令默认 25 秒，镜像拉取 240 秒，构建 120 秒。HTTP 仅向回环地址读取本轮唯一标记。工作目录包含构建标记、临时 Compose 配置和独立 public 目录，应用代码与身份配置都不进入测试容器。

|检查|通过条件|
|---|---|
|images、hello、linux-arm64|三镜像平台匹配，Hello World 正常退出，Alpine 内核与架构符合预期|
|python|CPython 3.12、中文 JSON 和 asyncio 断言通过|
|compose、buildkit|临时 Compose config 解析成功，最小镜像可构建、加载并读出本轮标记|
|lifecycle|检查状态、日志和 exec，同一容器重启后文件仍在，新实例无旧文件|
|volume、bind|卷跨实例摘要一致，只读挂载可读且拒绝写入，主机文件未变|
|http、dns|仅发布到主机动态回环端口，响应 200 且正文一致，另一个容器能按别名访问|
|limits|Inspect、cpu.max 和 memory.max 一致，获得 stats 采样|
|release、cleanup|停止和删除后不能连接原端口，本轮容器、卷、网络、镜像标签与工作目录已清理|

两轮结果与本机配置见[归档](../experiments/phase-3.1/)。首次需要网络。检查镜像摘要是否与归档一致，变化时标作新条件。每次执行生成唯一标签和单独输出目录。脚本接收 INT、TERM 或正常退出时尝试清理。若 daemon 离线，恢复后只读检查本轮资源，将 RUN_ID 替换为日志中完整的 securellm-p31- 前缀标识。

```bash
label="lab.securellm.phase31=${RUN_ID:?set the exact run ID}"
docker container ls -a --filter "label=$label"
docker network ls --filter "label=$label"
docker volume ls --filter "label=$label"
docker image ls --filter "label=$label"
```

确认本机 Context、标签及所有权再处理残留。基础镜像和构建缓存按设计保留。测试替身覆盖命令缺失、非本机端点、组件失败、状态码保留、重名、超时、错误正文和清理。完整 CI 只运行离线测试，真实冒烟测试独立执行。

## 一次性依赖探针

本次在仓库外的空临时目录里只挂载一份依赖清单。以下是复核步骤，先通过本地环境检查，在干净的仓库根执行。确认测试镜像来源，联网获得官方发布包。执行后仅移除本次临时文件。

```bash
set -e
tmp=$(mktemp -d /tmp/securellm-p31-deps.XXXXXXXX)
trap 'unlink "$tmp/requirements.txt" && rmdir "$tmp"' EXIT
uv export --locked --offline --cache-dir .uv-cache --no-emit-project --no-header > "$tmp/requirements.txt"
docker --context desktop-linux run --rm --platform linux/arm64 --cpus 2 --memory 1g \
  --mount "type=bind,source=$tmp,target=/deps,readonly" python:3.12-slim-bookworm sh -ec '
    python -m pip install --no-cache-dir --only-binary=:all: uv==0.13.1
    uv venv /tmp/env
    uv pip install --no-cache --python /tmp/env/bin/python --only-binary :all: --require-hashes -r /deps/requirements.txt
    uv pip check --python /tmp/env/bin/python
    /tmp/env/bin/python -c "import fastapi, uvicorn, pydantic, httpx, yaml, pytest"
    /tmp/env/bin/ruff --version'
```

[实测版本](../experiments/phase-3.1/environment-summary.json)只覆盖默认依赖与开发组。该探针不覆盖正式应用、Hybrid 或 Compose 服务启动。

## Phase 3.2 应用镜像

上文记录 Phase 3.1 的环境探针。本阶段另用 [Native 运行手册](docker-runtime.md) 中的三个入口验证真实应用。先核对 [26 个输入](../experiments/phase-3.2/build-manifest.json)，再核对标签、架构、用户、依赖和文件，最后在动态端口验证 HTTP、审计、额度、退出和重建。任一关键步骤失败即中止。本机实测见[报告](phase-3.2-report.md)，默认离线测试不连接 Engine。

## Phase 3.3 三目标

先执行环境与基础设施检查。用[三目标工具](../scripts/docker/README.md)构建，随后对每个目标执行 inspect 与 test。核对[清单](../experiments/phase-3.3/build-manifest.json)中的源码、镜像 ID 和输入摘要。服务需完成两轮回环请求、重建、重启和错误配置。批任务需同时通过断网复现和历史逐样本对照。独立构建及缓存实验见[测量方法](docker-image-benchmarks.md)。

## Phase 3.4 · 容器运行验证

先运行 `./scripts/docker/runtime.sh validate` 检查策略，再用 `./scripts/docker/runtime.sh inspect all` 核对实际实例，最后用 compare all 对照行为。前两项均不能单独替代[正式验收](phase-3.4-report.md)。

## Phase 3.5 · Compose

[多服务验证](phase-3.5-report.md)在历史冒烟之外增加了 93 项离线检查、跨容器 HTTP 和卷重读。运行 ./scripts/docker/compose.sh verify。

## Phase 3.7

make verify-current 包含直接容器和编排对照，make verify-final 再执行独立构建，历史基准使用 make verify-historical。 参见[工作流选择](docker-workflows.md)。
