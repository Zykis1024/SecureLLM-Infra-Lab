# Docker Desktop 验证入口

支持 macOS ARM64、Bash 3.2+、Python 3.12 与本机 Docker Desktop。3.1 探针仅用 Python 标准库，优先使用项目 .venv，回退到 python3。CLI 不在 PATH 时尝试用户安装目录及 Docker.app 的内置 CLI，不修改 Shell 配置。

```bash
./scripts/docker/check-environment.sh
./scripts/docker/smoke-test.sh
.venv/bin/python -m pytest -q -W error tests/test_docker_tools.py
```

1. [环境检查](check-environment.sh)只读。遇到未核实的上下文、端点、构建器覆盖或组件缺失会停止。仅支持本地 default 或 desktop-linux、Desktop 的 Linux ARM64 Engine 与内置 docker 驱动。
2. [冒烟测试](smoke-test.sh)先检查环境，再按需拉取三个官方镜像。使用临时构建、回环端口、网络、卷、只读目录与唯一标签。输出保存在 `artifacts/phase-3.1/`。Compose 仅解析临时配置。首次拉取需要网络与磁盘空间。
3. [离线测试](../../tests/test_docker_tools.py)以临时 CLI 替身验证失败路径，不需要运行 Docker。

PASS 表示断言通过，BLOCKED 表示前置条件未满足（退出 2），FAIL 表示本轮失败，SKIP 表示可选项目未执行。核心步骤失败即停止，后续未执行项不能计为通过。命令超时返回 124。成功须有最终 Result: PASS 和 cleanup 记录。

退出时先处理本轮容器，再清理网络、卷和临时镜像标签。若 Engine 中断或遇到不可捕获信号，按日志中的准确运行 ID 检查残留，恢复引擎后逐个核对所有权。禁止全局清理。参阅[完整操作与排错](../../docs/docker-validation.md)。

## Phase 3.2 · Native

本节测试端还需要已同步开发依赖的项目 .venv。可从其他目录以绝对路径执行。请通过 Shell 入口完成本机上下文校验。

```bash
./scripts/docker/build-native.sh
./scripts/docker/inspect-native.sh
./scripts/docker/test-native.sh
```

构建需要干净的 Git 工作树，按输入清单临时组装上下文，连续执行两次 Buildx 构建。检查命令按 ID 使用无网络短时容器，测试命令运行两轮真实 HTTP、三次新建、一次重启和五种错误配置。每个入口打印独立的 `artifacts/phase-3.2/<run_id>` 目录。仅回收标签 lab.securellm.phase32 匹配本次运行的容器，保留正式镜像。以退出码 0 和清理确认判断成功，命令超时 124，INT 与 TERM 分别为 130、143。失败定位只显示文件、行号、异常类型或操作码。详见[运行手册](../../docs/docker-runtime.md)。
