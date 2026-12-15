# 用一轮合成流量读懂两个网关

在 macOS ARM64 的 Docker Desktop 上运行。项目使用单 Worker 的 Native 与 Hybrid，后者启用 NeMo。两者都用 Mock 回复。本实验不读取常驻 kind 集群，也不向外部模型发请求。

## 三种入口

|用途|命令|结果|
|---|---|---|
|快速复算|`make test-observability`|只用默认测试环境，检查指标和已归档的原始样本|
|交付验收|`make obs-verify`|独立构建和运行，随机回环端口，结束自动回收|
|持续查看|`make obs-up obs-bench obs-status`|保留看板，再次采样运行 `make obs-bench`|

准备 Python 3.12、uv、Docker Desktop，首次执行 `make setup-all`。在干净检出执行 `make obs-prepare` 可以提前下载固定摘要的 Prometheus v3.5.1 和 Grafana 12.3.1。复用现有 Docker 缓存。构建沿用项目的三目标来源检查，只有两个网关和独立的 Native 客户端使用应用镜像。

打开 [Grafana](http://127.0.0.1:3000/d/securellm)，进入 Gateway performance。看板每 5 秒刷新，默认显示最近 15 分钟。先看两个采集目标是否为 1，再观察累计请求数。执行 `make obs-bench` 后对照 P95、服务端错误和策略命中。停止发流量后，分位数与错误占比会出现空窗。把时间范围调到实验时刻，或再执行一轮。

用完运行 `make obs-down`。此命令先核对本工作区的项目、容器、网络和应用镜像，删除本轮服务与专属标签，保留测量文件。Prometheus 和 Grafana 的运行数据在内存文件系统，重启后历史曲线会丢失。Prometheus 设置了 6 小时与 96 MB 的保留条件，仍受可用空间限制。不要手动删除状态文件、使用全局清理或直接对默认 Compose 项目执行 down。

## 数据流

```mermaid
flowchart LR
  C[独立采样容器] -->|HTTP| N[Native]
  C -->|HTTP| H[Hybrid]
  P[Prometheus] -->|每两秒拉取| N
  P -->|每两秒拉取| H
  P --> A[告警规则]
  G[Grafana] -->|PromQL| P
  C -->|核验规则与计数| P
  C -->|读取面板并通过代理查询| G
  C --> R[逐请求状态码与纳秒耗时]
  R --> V[离线复算与交叉检查]
```

只有 Grafana 发布到 127.0.0.1。网关、采样客户端与 Prometheus 只连接内部网络。Grafana 还使用单独的网络提供浏览器访问，匿名权限为 Viewer。能访问本机回环端口的人都能查看实验数据，勿转发该端口。实验密钥只用于本地合成流量。常驻实例的状态文件 `artifacts/phase-6/viewer.json` 采用仅属主可读写的权限，禁止上传。密钥通过标准输入交给采样进程，网关接收摘要。

## 怎样解释图表

|指标（统一前缀 securellm_）|单位和范围|
|---|---|
|`requests_total`|仅聊天 POST，按 2xx、3xx、4xx、5xx 和 aborted 分类。排除探活、文档与指标采集|
|`request_duration_seconds`|从进入聊天中间件到响应处理结束的累计直方图，涵盖鉴权、排队和策略处理，结束审计写入在外|
|`in_flight`|抓取时刻的并发快照，可能错过短突发|
|`policy_hits_total`|每个执行阶段的 MASK 或 BLOCK 决策，按引擎、方向和动作区分。同一请求可能产生多次决策|
|`process_cpu_seconds_total`|进程累计 CPU 秒。变化率的单位为核|
|`process_resident_memory_bytes`|Linux 工作进程的常驻字节，缺少对应文件时不生成该序列|

指标端点须显式设置 `SECURELLM_METRICS=1`。只在受控网络启用。每个进程单独维护计数器，当前部署每容器一个 Worker。扩展到多 Worker 之前需重新设计采集方式。没有用户、IP、路径、请求 ID、提示文本或模型输出标签。

看板使用 1 分钟窗口。P95 先对每条桶序列求速率，再按 mode 和 le 聚合并插值。5xx 与 4xx 分开，分母为所有聊天尝试。客户端 P95 来自原始请求排序，计入网络和读取响应的时间。窗口、边界和样本集不同，不应直接相减求网络耗时。

## 告警与故障排查

- `GatewayUnavailable` 在抓取连续失败 10 秒后触发。核查容器就绪、服务名和指标开关。
- `GatewayServerErrors` 在近一分钟出现 5xx 并持续满足条件 6 秒后触发。先查依赖可用性与后端超时。
- `PolicyBurst` 在 20 秒窗口内估计阻止次数达到 3 并持续 2 秒时触发。测试在两个模式下都等待 firing，再确认恢复。此规则用于演示，阈值未按线上流量标定。
- 前两条用 promtool 的时间序列用例校验，第三条用真实合成 HTTP 流量校验。规则由 Prometheus 求值，没有配置外部消息通知。
- 面板无数据时先运行 `make obs-status`，核对采集目标和数据源。回环端口冲突可直接做临时验收，不要终止占用端口的其他程序。
- 代码变更后，先用原工作区的 `make obs-down` 回收旧环境，再从干净提交重建。遇到资源身份不匹配时保留现场核对，避免误删其他实验。每模式每分钟上限 2500，连续复测遇 429 时等一个完整窗口。
- 实验输出见 [复算说明](phase-6-report.md)。合成流量只支持本项目的固定目标。
