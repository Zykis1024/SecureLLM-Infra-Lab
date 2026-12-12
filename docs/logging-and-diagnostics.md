# 诊断一次异常响应

先用 `make diagnose` 看工具和资源身份。再依次执行 `make status`、`make ports`、`make health`。如果 Docker 显示 healthy 且 HTTP 失败，优先复查发布端口和本机访问路径。发起探测时禁用代理继承和跳转。

应用生成结构化事件，Docker 保存进程输出。`make logs` 对每个受管容器只读末尾 50 行，可用 TAIL=1 到 200 调整。只计数允许的 event_type，包括 request_completed。未知事件和不可解析行不输出。空计数不证明没有请求。切勿复制原始日志、环境变量、参数或用户内容到 PR。

[stats](https://docs.docker.com/reference/cli/docker/container/stats/) 以单次采样展示 CPU、内存及上限、网络收发、块设备读写和进程/线程相关 PIDs。内存百分比以容器限额为分母。I/O 通常为累计量，对同一容器两次做差才可讨论区间变化。重建后重新取基线。

|CLI code|判断与处理|
|---|---|
|0|通过，仍需核对目标和范围|
|1、2|本地文件权限或参数问题，核对路径与帮助|
|3|前置条件缺失，检查 doctor|
|4|状态、归属或操作冲突，停止写操作并核对所有者|
|5|服务未就绪，核对两个健康信号|
|6|子任务失败或异常，按检查项重跑|
|7|清理不完整，保留记录并检查残留|
|124、130|超时或中断，核对状态后恢复|

外层 Make 通常以 2 表示配方失败。`scripts/ops/run.sh health --json` 可直接获得 CLI 状态。有子进程状态时另见 raw_exit。shell 管道需关注 [pipefail](https://www.gnu.org/software/bash/manual/html_node/Pipelines.html)，不能只看末尾程序是否成功。
