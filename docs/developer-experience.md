# 从独立脚本到统一工作流

开发者体验可以从三件小事判断。第一次运行能否发现入口，重复执行是否可预期，出错后能否知道下一条命令。

|任务|独立入口|现在|
|---|---|---|
|发现任务|查阅多份说明|make help|
|同步两个环境并检查依赖|两次 uv sync 和两次 pip check|make setup-all|
|开发提交前|逐项检查锁、依赖、格式、编译和脚本|make check|
|运行双网关|scripts/docker/compose.sh up dual|make up-dual|
|选择正确地址|scripts/docker/compose.sh status 后拼接路径|make ports|
|分层验收|分别启动 Python、Docker 和 Compose 流程|make verify|

`make verify-fast` 无需启动 Docker。改动 NeMo 时应补 `make test-enhanced`。环境异常先看 `make doctor-python` 的 missing 字段，服务异常先看 `make status`。重复启动同一模式会重新核验，切换模式需显式关闭。

代价也很具体。任务表、帮助、运行状态协议和回归用例要共同维护。在 [入口测试](../tests/test_operations.py) 里核对帮助与分派器的目标集合。评估操作耗时请读[测量边界](operations-benchmarks.md)，命令减少不等于程序变快。

## Phase 3.7

从[新克隆](docker-fresh-clone.md)开始。已有 62 个目标保留，新增 13 个当前与复现入口。 参见[工作流选择](docker-workflows.md)。
