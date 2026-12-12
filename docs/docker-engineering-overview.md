# Docker 工程地图

从 [FastAPI 应用](../app/main.py) 到一次可核对的交付，分成三个问题。构建得到了什么，运行时实际启用了什么，用户观察到的行为是否保持。以下链接把每个问题和对应证据放在一起。

|阶段|工程决策|验证方式|
|---|---|---|
|[3.1](phase-3.1-report.md)|在 Apple Silicon 上使用 Desktop 的 Linux 虚拟机|预检本地 context、平台及构建器，再启动受控容器|
|[3.2](phase-3.2-report.md)|将单 Worker 网关打包|对照宿主机和容器 HTTP|
|[3.3](phase-3.3-report.md)|公共基础层与三个目标|分开核对 Native、Hybrid、Evaluation 的文件和包|
|[3.4](phase-3.4-report.md)|把运行约束集中到策略文件|比对实际引擎配置与进程属性|
|[3.5](phase-3.5-report.md)|按需编排五服务|真实服务 DNS、HTTP、生命周期与卷持久性|
|[3.6](phase-3.6-report.md)|Make 统一入口|重复、并发、失败与资源归属|
|[3.7](phase-3.7-report.md)|当前检出可独立构建并启动|干净克隆、版本化三镜像、历史隔离、独立复建|

[Dockerfile](../Dockerfile) 定义实际产物。[compose.yaml](../compose.yaml) 描述拓扑。当前模式只叠加临时的 image 字段。[任务表](../scripts/ops/tasks.py) 保留分层执行能力。[综合报告](phase-3-final-report.md) 汇总阶段结果，详细判据见[验收矩阵](docker-acceptance-matrix.md)。

边界为本机单进程、合成身份、确定性模型和回环 HTTP。真实 GPU 推理、生产部署、多机容错和生产负载评估均留待后续。
