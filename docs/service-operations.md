# 本地服务操作

1. 先看 `make status`。无记录显示 NOT_STARTED。若使用旧脚本启动，请回到原入口管理。
2. 用 `make up` 选择 Native，或用 `make up-hybrid`、`make up-dual` 明确选择。启动会执行合成业务检查。切换先 `make down`。
3. `make ports` 为每个服务返回实际的 /health、/docs、/openapi.json、/v1/chat/completions 路径。最后一项需要 POST，合成环境也受认证与限流约束。容器端口为 8000，宿主机端口动态分配。
4. `make health` 同时检查 Docker Health 和 HTTP 响应。服务列表不全会报错。`make logs TAIL=30` 与 `make stats` 读取受控摘要。
5. [restart](https://docs.docker.com/reference/cli/docker/compose/restart/) 保留 ID，检查新的启动时间。[recreate](https://docs.docker.com/reference/cli/docker/compose/up/) 强制替换容器，禁止拉取和重建镜像，重新核验业务。两者都应再次查询端口。
6. `make down` 关闭本项目的手动资源并检查释放。再次执行应成功。自动验收另用独立项目，不借用这组容器。

状态机见[架构](architecture.md)。RUNNING 是项目汇总状态之一，Docker 的 running 仅说明主进程存活。PARTIAL 表示预期成员不全或只有部分运行。归属不明时先查[故障手册](troubleshooting.md)，不要删记录重试。
