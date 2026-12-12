# 容器实验方法与再测

## 问题与控制

应用内容相同时，构建缓存能省多少时间？在同一运行条件下，增加 NeMo 会改变哪些启动与资源观测？使用 M5、24 GiB、macOS 27.2.1，Docker Desktop 4.102.0，Linux ARM64，内置 docker 驱动。固定 Python 基础摘要、uv 版本、锁、应用和策略。具体版本见[实验环境](../experiments/phase-3.3/environment.json)。

```bash
./scripts/docker/check-environment.sh
./scripts/docker/build-images.sh all
./scripts/docker/benchmark-images.sh all
./scripts/docker/verify-reproducibility.sh all
```

工作树须干净，两套宿主机环境需可用。构建实验按目标顺序运行，镜像只加载本机。控制组采用独立项目缓存 ID 和 --no-cache，基础层预载。随后用相同输入测三次。Native 再改临时注释三次，每个候选均跑服务对照，随后另作预热和两次离线包安装。正式构建的 cache 状态按日志记录，单列为 delivery。构建计时包含 Buildx 调用与加载，不含其后的检查和 HTTP 对照。使用 Engine 报告的 Size 和 RootFS 层数。

## 启动与采样

[运行脚本](../scripts/docker/runtime.py)用 monotonic，从创建前计时，分别记录创建完成、Running、首次回环 HTTP 健康响应及 Docker Healthy 的累计时间。stop 单独计时。各模式三次新建取中位数，重启不混入。探测和 CLI 轮询都会产生延迟。

限制每个服务为 1 CPU、1 GiB、单 Worker。生命周期测试以 docker stats --no-stream 分别在空闲、请求窗口和结束后采样，另存网络及块设备计数。每个阶段一个点，采样窗口可能覆盖空闲时间。Native 另在 512 MiB 下单轮验证。短时批任务结束前未取得可用的 stats，另跑同一镜像，记录 Linux 进程最大常驻集 KiB。它和容器内存口径不同。

[启动原始值](../experiments/phase-3.3/startup-measurements.csv) · [资源原始值](../experiments/phase-3.3/resource-observations.csv) · [构建计时](../experiments/phase-3.3/build-measurements.csv) · [批任务](../experiments/phase-3.3/evaluation-validation.json)

网络下载、共享存储、Desktop 调度和采样开销均未隔离。没有持续并发或真实推理，不能估算吞吐量、尾延迟、生产容量或服务等级。
