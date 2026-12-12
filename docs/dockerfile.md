# 从源码到 Native 镜像

当前构建请看[多阶段设计](docker-multi-stage-build.md)和[缓存实验](docker-build-cache.md)。先安装依赖，再将同路径虚拟环境复制进目标。下文保存 3.2 单阶段设计作为历史对照。

[正式文件](../Dockerfile)在项目根目录。下面是 1f7af83 的完整构建定义。解释指令时对照 [Dockerfile 参考](https://docs.docker.com/reference/dockerfile/) 和 [uv 容器集成指南](https://docs.astral.sh/uv/guides/integration/docker/)。

```dockerfile
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SECURELLM_GUARDRAILS_MODE=native

COPY pyproject.toml uv.lock ./
RUN --mount=from=ghcr.io/astral-sh/uv:0.13.1@sha256:4a1f3666816dafadd20ceb71eac9a7d56d7ef30279f7d64048519ab901ada336,source=/uv,target=/usr/local/bin/uv \
    uv --version && uv sync --locked --no-dev --no-install-project \
        --no-python-downloads --no-build --no-cache --python /usr/local/bin/python

ENV PATH="/app/.venv/bin:$PATH"
COPY app/ ./app/
COPY config/ ./config/
USER 65532:65532
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --start-interval=1s --retries=3 \
    CMD ["python", "-c", "import http.client,json,sys; c=http.client.HTTPConnection('127.0.0.1',8000,timeout=2); c.request('GET','/health'); r=c.getresponse(); sys.exit(0 if r.status==200 and json.load(r)=={'status':'ok'} else 1)"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--workers", "1"]
```

|指令|为什么这样写|怎样复核|
|---|---|---|
|FROM|选用在 ARM64 实测可用的 Python 3.12 Debian Bookworm slim，固定镜像摘要，避免随标签漂移|核对清单的 base_image_digest，镜像中 Python 3.12.16|
|WORKDIR|后续文件及解释器环境放在 /app，确保 app.main 可导入，策略和 app 互为同级目录|检查 WorkingDir 和 policy_loader.py 的默认路径|
|ENV|禁写 pyc，取消 Python 输出缓冲，明确 native 默认模式|检查 JSON 审计和非特权用户下的运行|
|第一条 COPY|先提供 pyproject.toml 和 uv.lock，应用改动可以复用依赖步骤|对照两次构建的 cached_steps|
|RUN|BuildKit 仅在这步挂载官方 uv 0.13.1。锁不匹配即失败，禁开发组、项目自身安装、解释器下载、源码构建和安装缓存。不选 nemo extra|项目直接导入源码，无需打包为 wheel。缺 Linux ARM64 wheel 时构建会失败，应查依赖，不能跳过锁|
|PATH|让 python 解析到镜像内新建的 .venv|验证 sys.prefix 为 /app/.venv|
|后两条 COPY|复制 app 下 Python 和 config 下两份 YAML。Hybrid 初始化先读取 markers 文件，保留它才能检验 SDK 缺失的真实错误|比较每个文件 SHA-256|
|USER|数值 UID/GID 65532 以只读方式使用应用文件|实测进程 uid，完整加固另行验证|
|EXPOSE|声明容器 TCP 8000|实际发布由运行命令控制|
|HEALTHCHECK|直接使用标准库，2 秒 HTTP 超时、3 秒命令超时。前 5 秒按 1 秒探测，随后 10 秒，连续失败阈值 3。只有 200 和精确 JSON 同时成立才返回 0|检查容器状态并独立测首次 HTTP 成功|
|CMD|exec 数组直接运行单进程 Uvicorn，关闭其访问日志，保留应用审计|检查默认命令、停止时关闭记录及退出码|

## 上下文边界

[.dockerignore](../.dockerignore) 按 [Docker 上下文规则](https://docs.docker.com/build/building/context/)默认排除全部，再允许依赖文件、app Python 和两个 YAML。Dockerfile 和忽略文件由构建器读取。构建脚本还按文件清单把普通文件写进临时目录，拒绝符号链接和未跟踪的输入。26 个文件合计 199885 字节，统计文件内容长度，不含目录、协议和传输压缩开销。

.git 可能包含历史及远程配置，.venv 和 .venv-nemo 依赖宿主平台，测试与实验数据无运行用途，.env、密钥及审计原文均不进入构建。脚本和文档也在上下文外。新增配置时同时更新白名单、文件清单与镜像检查。
