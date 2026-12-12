# 按任务选 Profiles

在仓库根目录执行 `./scripts/docker/compose.sh` 加下列参数。需要本机 Docker Desktop、宿主环境以及[已核对的镜像](../experiments/phase-3.5/image-provenance.json)。

|参数|激活组合与结果|
|---|---|
|`validate`|解析全部，逐组核对默认空集、五个单项与双网关，不启动容器|
|`up native` / `up hybrid`|对应网关常驻，integration 短任务验收后退出|
|`up dual`|native + hybrid，分别运行短客户端。dual 是脚本参数|
|`status` / `down`|查手动实例或关闭本次手动项目|
|`test native` / `test hybrid` / `integration dual`|选择目标，两轮宿主和 integration 对照，完成后关闭|
|`evaluate` / `storage-test`|evaluation 写入，review 复核，导出并回收|
|`verify`|组合三种拓扑、独立 Docker 参考与离线项目|

按 [Profiles 规则](https://docs.docker.com/compose/how-tos/profiles/)，未配置 profile 的服务通常默认参与。本项目每项都指定了 profile。显式指定目标可以激活它，但不会顺带运行同组所有服务。`docker compose --profile native --profile hybrid config --services` 适合在无外部变量的环境理解组合。不要用通配符直接 up，客户端还需要输入，读取器也需要有效报告。profile 不提供访问控制。
