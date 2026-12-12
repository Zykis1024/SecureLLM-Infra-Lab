# 端到端验证的取证方法

|层次|调用|验证依据|
|---|---|---|
|离线|make verify-python|默认与增强套件、数据集和历史复现|
|构建|make build-current|从 Git 读取受控文件，核验镜像配置、UID、依赖与入口|
|直接容器|verify-current 的 runtime-current|Native、Hybrid 对照宿主机，Evaluation 断网运行|
|编排|verify-current 的 compose-current|服务配置、实际身份、网络、DNS、HTTP 和存储|
|复建|make verify-reproducibility|独立临时构建，再次比对清单与行为|
|历史|make verify-historical|原始镜像、现有冒烟和加固验收|

## 一条请求如何核验

[parity.py](../scripts/docker/parity.py)定义合成身份、用例和观察值。[网关对照](../scripts/docker/compose_gateway.py)使用宿主机、容器回环入口和内部客户端构造可比较记录。固定比较预期状态、响应语义、允许或拒绝、业务事件与模型行为，历史观察摘要也参与核对。动态容器 ID、端口、独立运行 ID、时间戳和耗时作为环境证据保留，不能把正常动态变化当作业务差异。不要临时删掉失败字段以通过验证。

## 一轮离线评测如何核验

[批任务](../scripts/docker/batch.py)对照 60 条结果及指标，显式限定允许变化的运行条件，同时要求源码与锁摘要可追溯。[存储验证](../scripts/docker/compose_storage.py)通过无网络的写入任务和只读 Reader 核对文件集合、指标与双轮复现。结果保留至跨 down 复核完成后才删除卷。

完整 Compose 运行含前三轮三种拓扑和一个存储项目。前两轮执行完整契约，第三轮验证生命周期。独立 integration-current 只覆盖 Dual 的两轮契约。计数有交集，不能相加。
