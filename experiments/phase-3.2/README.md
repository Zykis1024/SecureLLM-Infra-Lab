# Native ARM64 实验 · 2026-12-12

[源提交](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/1f7af8325a65db3fdf5939388036b70c86629eb1)基于 0e344af。按[运行手册](../../docs/docker-runtime.md)在干净提交依次执行 build-native.sh、inspect-native.sh 和 test-native.sh。本目录是一次正式验收的精选输出。复测目录为 `artifacts/phase-3.2/<run_id>`，不会改历史记录。

|原始结构化记录|读法|
|---|---|
|[构建清单](build-manifest.json)|UTC 时间，输入文件内容 SHA-256，构建耗时为秒，第二次结果用于验收|
|[镜像检查](image-inspection.json)|受限字段，Healthcheck 时间为纳秒，文件清单与清单中 app 和 config 部分一致|
|[应用验证](application-validation.json)|按轮保存预期和实际状态、耗时毫秒，记录配置错误及生命周期|
|[逐项对照](behavior-parity.json)|同轮同名场景一一对应，body 和 audit 为规范化数据的 SHA-256。quota 的 1/0 表示限制 1，剩余 0|
|[启动测量](startup-measurements.csv)|从 create 前同一时点累计，单位毫秒。每行新容器，重启单独列入应用验证|
|[资源观测](resource-observations.csv)|第三个容器的三次采样，内存、网络、块设备按 CLI 显示精度折算成字节，CPU 为百分数|
|[验收摘要](validation-summary.md)|实际结果与复核方法|

原始头、测试身份、配置值、原始响应与日志不归档。恢复实验条件需要相同构建输入、平台及测试程序。重建耗时、端口、ID 和时间戳可以变化。
