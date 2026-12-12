# 读懂一份最小权限记录

进程能否访问文件，首先要看内核使用的数字身份。UID 0 表示 root，GID 标识组。三个目标的 Dockerfile 已用 `USER 65532:65532`。基线继承此默认值，加固组再由 `--user` 明确选择同一身份，避免把换用户混入对照。

## 从配置到进程

|核验层次|基线|加固|如何解释|
|---|---|---|---|
|镜像与 Config.User|65532:65532|65532:65532|检查创建时是否覆盖默认身份|
|Privileged、CapAdd|false、空|false、空|不要求特权模式及额外能力|
|CapDrop|无显式删除|ALL|移除可授予的 Linux 能力集合中的全部默认项|
|PID 1 的 CapEff|0|0|采样时没有有效能力。两组值相同仍需查 CapDrop|
|NoNewPrivs|0|1|限制后续 exec 获得新权限，不能收回已有权限|

Capabilities 把传统 root 的部分权限拆成可单独管理的项。此处只需读取代码、执行 Python，并在服务模式监听 8000，无需额外设备、主机 PID 或 IPC 共享。沿用引擎默认安全机制，没有自定义 seccomp 或逐条验证其规则。参见 [Docker Engine 安全说明](https://docs.docker.com/engine/security/)。

Native、Hybrid 都在就绪与重启时检查。Evaluation 的长 Hybrid 作业采集同样的 PID 1 字段，其他短作业只记录创建配置。`docker exec` 内 Python 的有效 UID/GID 单独记录，避免将辅助进程误当成主进程。见[核验代码](../scripts/docker/runtime_inspection.py)及[观测](../experiments/phase-3.4/privilege-validation.json)。

## 如何处理权限不匹配

先对照实际 UID/GID、工作目录和挂载模式。例如批处理读策略成功，写报告失败时，应检查专用输出目录对该身份是否可用。Desktop 的目录共享语义可能不同于原生 Linux，迁移时重新验证权限，不把镜像默认身份或本机成功当成跨平台保证。
