# 给每个实验设定预算

M5 宿主有 24 GiB 统一内存。Docker Desktop 的 Linux 虚拟机向 Engine 提供 10 个 CPU 和 8,319,430,656 字节内存。单个容器又受 cgroup v2 约束。这三个数值分别描述硬件、虚拟机和进程组。参见 [Desktop 资源设置](https://docs.docker.com/desktop/settings-and-maintenance/settings/) 和 [Docker 资源约束](https://docs.docker.com/engine/containers/resource_constraints/)。

|字段|实际值|解释|
|---|---:|---|
|NanoCpus|1000000000|一个逻辑 CPU 的时间配额，不绑定特定核心|
|Memory|1073741824|两组均 1 GiB，包含需要计费的临时页|
|MemorySwap|2147483648|本次引擎显示的内存加交换上限，未显式设置，不能据此推断交换量|
|PidsLimit|加固 128|限制包括线程在内的任务数。基线没有显式指定，上级仍可能限制|

## 怎样解释观测

[资源 CSV](../experiments/phase-3.4/resource-observations.csv) 来自 docker stats 单次输出。CPU 是采样间隔内的利用率。内存从 CLI 显示值换算为字节，保留显示精度限制。RSS 统计单进程驻留的物理页，直接相加可能重复计入共享页。容器汇总和 CLI 缓存口径不同，不能用两者之差估算泄漏。

在相同预算下，Hybrid 还需装载 NeMo、规则和传递依赖。对照[启动和资源表](docker-runtime-benchmarks.md)时，应先比较同一镜像的两个 Profile。观察点只有 idle、during、after 三个。短作业若在采样前结束，记录 null，不能把空值填成零。

如果进程提前结束，先结合退出码、OOMKilled、健康状态和应用关闭记录判断原因。正式验收没有观察到 OOMKilled。没有执行资源耗尽试验，也不能据此为并发推理估算容量。

## Phase 3.5 · Compose

[双网关采样](docker-compose-benchmarks.md)按服务记录 CPU、字节和任务数，每项有独立预算，不能用网关合计代替虚拟机总占用。

## Phase 3.7

先 make down，再用 make clean-current 移除本检出的当前标签。历史标签与 BuildKit 缓存始终保留。 参见[工作流选择](docker-workflows.md)。
