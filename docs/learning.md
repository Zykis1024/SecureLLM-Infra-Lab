# 从一次请求理解网关

## Phase 0 · 先确认运行的是哪个 Python

系统的 `python3` 和项目里的 `.venv/bin/python` 可以指向不同版本。虚拟环境让项目使用独立的依赖目录。这里直接写解释器路径，换一个终端也能确定用的是哪一份。首次执行 `uv sync` 时，uv 读取 `pyproject.toml` 的版本约束和 `uv.lock` 的精确解。加 `--locked` 可以防止不知情地改锁，`--no-build` 要求使用预构建包。

```bash
uname -m
python3 --version
python3.12 --version
.venv/bin/python -c 'import platform, sys; print(sys.executable, platform.machine())'
git status --short --branch
```

**练习**。对比两条版本命令，确认项目解释器路径包含 `.venv`、架构为 arm64。再用 `git check-ignore -v .venv/bin/python .env` 找出排除规则，解释为什么版本库应保留锁文件、排除虚拟环境与密钥文件。

## Phase 1 · 跟着“你好”走一遍

1. [README 启动命令](../README.md)中的 `app.main:app` 表示从 `app/main.py` 导入名为 `app` 的对象。Uvicorn 监听回环地址，把 HTTP 请求交给 ASGI 应用。端口用于区分同一台机器的服务。
2. [app/schemas.py](../app/schemas.py) 把 JSON 转成 ChatRequest 和 Message。缺字段、空白文本、错误角色会在调用模型前被拒绝。字段校验只关心形状与边界。判断内容能否发送给模型需要后续的策略层。
3. [app/main.py](../app/main.py) 的 `create_app` 默认装配 Mock，也允许测试替换后端。chat 拿到已验证消息后等待模型，最终封装 ID、时间、模型名和一条回复。异常处理器只给出说明，避免把校验器保存的原始输入放回错误体。
4. [app/adapters.py](../app/adapters.py) 的 Protocol 写出约定。适配器实现异步 `complete(messages)` 并交回字符串。Mock 对最后一条消息返回 `Mock: 你好`。每次调用有 2 秒预算，只有明确可重试的错误允许第二次调用。超时直接报 504。普通失败报 502。
5. [tests/test_adapters.py](../tests/test_adapters.py) 直接调用 Python 对象，验证回复、取消和调用次数。[tests/test_api.py](../tests/test_api.py) 通过 HTTPX 将请求在进程内送入 FastAPI，验证序列化、状态码和异常处理。[tests/conftest.py](../tests/conftest.py) 指定 asyncio 执行测试并捕获 DEBUG 及以上级别日志。只有单独启动服务再 curl，才能发现端口占用等进程外问题。

### 手动练习

- 按 README 启动，连续发送两次相同请求。找到两次都相同的回复和每次变化的 ID。时间戳只有秒精度，可能相同。
- 把最后一条角色改为 `assistant`，观察 422。改回 `user`、把文本改成空格，再对比错误说明。用 `.venv/bin/python -m pytest -q -k invalid` 运行相关用例。
- 用 `.venv/bin/python -m pytest -v tests/test_adapters.py` 找出请求最多尝试几次。思考如果后端已经处理请求，盲目重试可能造成哪些额外费用。

### 常见问题

|现象|先检查|处理|
|---|---|---|
|找不到 fastapi 或版本不符|当前目录和解释器路径|回到项目根目录，按 README 同步，使用 `.venv/bin/python`。|
|uv 无法写入缓存|是否可写项目目录|使用 `--cache-dir .uv-cache`。仅在本机已有完整缓存时追加 `--offline`。|
|PyPI 域名解析失败|网络与执行环境的网络授权|使用获准访问 PyPI 的环境，保留 TLS 和哈希校验。|
|Address already in use|端口已被占用|把服务和 curl 的端口一起改为 8001。|
|Operation not permitted 或 curl 连接失败|运行环境是否允许回环监听和访问，服务终端是否仍在运行|在允许本地联网的终端启动并请求同一地址，保留 127.0.0.1。|
|400 或 422|JSON 引号、Content-Type、最后一条消息|先复制 README 示例，再一次改一个字段。|
