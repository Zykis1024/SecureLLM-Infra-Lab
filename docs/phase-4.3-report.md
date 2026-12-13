# Phase 4.3 · Docker Image Build CI 工具版报告

2026-12-13 · [PR #18](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/18) · [工具版 Actions](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49056683301) · [实验包](../experiments/phase-4.3/)

## 样本身份与覆盖

基线 3870ee512c3df6e7f10b3b320d21a2598a170319。开发头 d1878f67756d28284a34a2d056a5e2699c69b039。实际 PR 检出 895d1bd507f031adcacaaab2bf951f3cbf9480ac。两者文件树为 6625b62f3954702f2f3d4fce56fa06b4e7f2bcf7。Linux 的 evaluation 来源指向 PR 测试合并提交，Mac 为原开发头。最终文档提交及主线结果请核对同一 PR 最终说明。

|原检查|本轮验证|结论|
|---|---|---|
|Fast、默认、增强、Python gate|保留原依赖、锁、Ruff、编译、Shell、收集和双模式复现，增加 68 个镜像 CI 离线用例|152/734/752 → 220/802/820，增强含 18 个 SDK 测试，不能相加|
|平台工作流独立手动入口|保留 Python 诊断|不能代替完整 CI|
|Mac Docker 历史与 current|原管理入口仍限制 Desktop，分别执行历史和当前回归|参见 regression.json|
|Linux Docker|新增两轮三目标和最终 gate|六个实际 job 成功，工作流使用只读权限|

Native 与 Hybrid 各 60 条，Mock 调用分别 55 和 50 次，SDK 事件分别 0 和 100。干净克隆从工具提交重建双环境，独立执行 ci-full，16 项检查全部成功。Git 克隆不继承工作目录，下载源和宿主基础设施可能共享。未单独证明无缓存构建。

## 构建结果

下表按 native、hybrid、evaluation 分组。时长为顺序构建并加载的实测秒数，不含检查时间。每平台一组双轮样本，共享本次引擎缓存。MiB 按引擎报告的 Size 除以 2^20，不能相加推断磁盘占用或仅归因于 CPU 差异。

|目标|包数|AMD64 MiB|首轮 / 复建秒|ARM64 MiB|首轮 / 复建秒|
|---|---:|---:|---:|---:|---:|
|native|15|131.27|9.94 / 0.14|219.57|2.43 / 0.30|
|hybrid|67|336.38|11.17 / 0.14|484.26|4.60 / 0.84|
|evaluation|67|336.60|5.41 / 0.13|484.61|1.34 / 0.94|

GitHub Ubuntu x64 Engine 28.0.4、Buildx 0.39.1，Desktop Engine 29.10.1、Buildx 0.39.0。均使用 docker driver 和镜像 Python 3.12.16。工具版 CI 从创建至最后更新时间 144 秒，其中 Docker 作业 50 秒，内部双轮命令 40.78 秒。此前 Python 工作流约 83 秒，样本环境与工作量不同。队列时间未独立测量，无账单或缓存命中率结论。

两端各自的两轮来源、平台、输入、依赖、应用文件、选定配置和层 DiffID 一致。Linux 本地 ID 一致。Mac 默认 ID 改变。另做六次本机导出，取 Buildx metadata 的 containerimage.digest 与 Docker Descriptor 对照，默认 ID 对应 OCI index。显式选择 linux/arm64 后每个目标两次返回同一平台 ID。未取得独立 config blob digest，也未定位具体索引字节差异。证据支持同平台受检内容复现，不支持全镜像逐字节一致。

## 失败与限制

1. 真实模板错误。网关可省略 Entrypoint，改为按可选字段读取并验证对应目标的命令。
2. 真实历史复验。首次历史验收 17/18，Compose 返回 1。观察记录的起始提交为 3870ee5，结束前 HEAD 已变为 d1878f6，违反脚本尾部来源不变条件。原命令未保留内部异常栈，不能确定唯一根因。固定提交重测 18/18。
3. 受控实机故障。临时上下文缺少 uv.lock 时 Buildx 退出 1，任务码 6。错误预期平台在 inspect 被任务码 4 拒绝。两次均清理标签并阻断后两项，恢复后单轮三目标通过。离线 gate 测试覆盖取消、跳过、过期和错误集合，未故意破坏远端 PR。
4. 仓库主线查询 protected=false，分支规则 API 返回 403，未知规则不能按已启用强制保护描述。CI 没有扩展发布权限。回退应通过新 PR 反向撤销工作流与配套代码，保留既有 Python gate 和实验记录，重新检查主线。

[技术流程](docker-image-build-ci.md) · [质量契约](docker-image-verification.md) · [学习问答](learning-phase-4.3.md) · [面试素材](interview-docker-ci.md) · [下一阶段](docker-ci-readiness.md)
