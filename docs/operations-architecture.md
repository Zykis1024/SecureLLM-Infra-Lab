# 运维入口的调用链

|层次|责任|例子|
|---|---|---|
|[Makefile](../Makefile)|可发现的目标和固定路由|up-dual|
|[run.sh](../scripts/ops/run.sh)|切换到根目录并选择解释器|优先本项目环境|
|[CLI](../scripts/ops/__main__.py)|约束操作名、设置时间预算、汇总结果|verify|
|[环境](../scripts/ops/environment.py)与[服务](../scripts/ops/services.py)|检查历史镜像，管理一个手动项目|health|
|[历史工具](../scripts/docker/README.md)|Docker CLI、Compose CLI、运行策略、容器内契约|compose.sh verify|

例如 `make check` 直接调 uv、Ruff 和 Python。`make health` 先用 common.sh 检查 Desktop，通过项目标签选择容器，再用宿主机访问回环地址。`make integration` 经独立脚本启动临时项目，复用测试数据和清理断言。

[参数解析](https://docs.python.org/3.12/library/argparse.html)只接受公开动作。[子进程](https://docs.python.org/3.12/library/subprocess.html)使用参数列表和超时，预检命令采用固定 Bash 片段。验收步骤记录执行顺序和原始失败码，独立步骤继续，最终保留失败。诊断概要见 [故障手册](troubleshooting.md)。

`artifacts/phase-3.5/manual.json` 只记录手动项目选择。真实资源、端口和健康度从引擎读取。工具不会管理远端集群或接管其他检出目录。状态与锁见[并发设计](idempotency-and-concurrency.md)。

## Phase 3.7

发布记录单独保存在 artifacts/phase-3.7/current.json。保留原服务记录体系，用管理器与发布身份核对选择。 参见[工作流选择](docker-workflows.md)。
