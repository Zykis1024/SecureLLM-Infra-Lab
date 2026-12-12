# Docker Compose 从单容器到项目

先看 [compose.yaml](../compose.yaml)。一条 `docker run` 可以创建并运行一个容器。要让两个网关和一个测试进程互相找到对方，还得协调网络、端口、启动条件和清理范围。Compose CLI 读取声明，向同一个 Engine 提交操作。Compose 命令结束后，已启动的后台服务由 Engine 继续运行。

## 阅读顺序

1. Compose Specification 描述字段与类型。这里使用标准文件名，未写旧版 version。YAML 用缩进表示层次，`-` 开始列表项，`"no"` 明确为字符串。`&runtime` 定义锚点，`<<: *runtime` 把映射合入服务。合并同名键时要检查完整子树。
2. Project 是本次运行的一组资源。Service 定义如何运行，Container 是有 ID 和状态的实例。`docker compose --profile native config --services` 可查看服务名，不能证明实例存在。日常使用项目脚本隔离环境。
3. Network 让客户端按服务名访问网关。Volume 存放两轮报告。Profile 决定当次启用哪些定义。服务有五个，镜像只有三个，默认无激活项。
4. 先执行 `./scripts/docker/compose.sh validate`，再按[模式表](docker-compose-profiles.md)选择入口。查看[网络](docker-compose-networking.md)和[数据](docker-compose-storage.md)可分清 HTTP 流量与离线任务。

适合复现实验和单机联调。没有跨节点调度、持续协调或生产身份托管。参考 [Compose CLI](https://docs.docker.com/reference/cli/docker/compose/) 与 [Services](https://docs.docker.com/reference/compose-file/services/)。
