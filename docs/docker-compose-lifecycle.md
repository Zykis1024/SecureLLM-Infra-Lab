# 用状态与请求验证生命周期

[实验代码](../scripts/docker/compose_gateway.py)把 create 和 start 分开计时，所有初次到达时间从 create 前起算。先看进程 Running，再请求回环健康接口，最后等镜像 Healthcheck 变为 healthy（上限 35 秒）。并行观测双服务，取较晚者。健康成功后才执行合成业务契约。CLI 自身另有超时限制。

|动作|判断依据|
|---|---|
|create / start|创建配置后启动，核对服务集合和动态端口|
|重复 up|相同配置下等待就绪，比较 ID|
|stop / start|确认退出、关闭日志和端口释放，原容器再次就绪|
|restart|相同 ID，重测首次请求和触发限流的后续请求|
|强制 recreate|仅替换目标，要求新 ID 并复测服务名与 HTTP|
|run|一次性任务检查退出码、OOM 状态与输出内容|
|down|删除项目容器和网络，普通 down 保留命名卷|

`./scripts/docker/compose.sh verify` 第三轮分别操作单 Native、单 Hybrid 和双服务中的 Native。双服务中单独停止目标时请求另一端，最后比对同伴的 ID 与启动时间。配额跨重启测试同时受三秒窗口影响，时间过长时没有因果证明。详细见[生命周期数据](../experiments/phase-3.5/lifecycle-validation.json)。

服务停机后不会自行恢复。手动项目可用 status 看实例，down 后按原模式 up 会创建新项目。参照 [启动顺序](https://docs.docker.com/compose/how-tos/startup-order/) 与 [restart](https://docs.docker.com/reference/cli/docker/compose/restart/)。
