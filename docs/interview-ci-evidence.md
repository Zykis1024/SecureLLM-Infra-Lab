# 从可下载到可复核 · 面试笔记

以下讲述均是 AI 辅助的个人实验。按时间逐层展开。运行号、结果和成本口径见[实验报告](phase-4.5-report.md)。

## 30 秒

我给 FastAPI 网关的 CI 增加了两类受限依赖缓存。每次成功的构建都会留下八个文件，另一个 Runner 负责按 ID 下载，并对照提交、测试和运行镜像。缓存没命中可以重新构建，验收报告缺失会阻止放行。

## 1 分钟

我先保留了 Python 测试、真实 NeMo 路径和 Docker 双轮构建，再拆开可丢弃的依赖数据和必须保存的运行结果。宿主只复用两个锁定 wheel。构建端只传 native 的依赖层。报告把三种镜像和实际运行的网关、客户端及评测卷关联起来。最终门还会对照生产者和下载者的摘要。完整重跑后我分别检查实际消费和总耗时。单次差值不能说明长期收益。

## 3 分钟

可以沿一次 PR 讲解。先解释 head、base 与 GitHub 构造的合并树。Python 快检后默认和增强并行，核对收集集以及额外 18 项 SDK 测试。Docker 作业按事件选择域，在空环境验证 wheel 消费。独立构建器从本地 OCI 目录导入，首轮依赖步骤有对应命中才能证明复用。再解释双轮的目的，第二轮三种镜像要真正参与服务和离线评测。镜像 ID、审计数量、重建后卷内容及清理都是判断条件。

接着展示一份报告。包内有六个 JSON、可读摘要和清单。生产者先计算清单哈希，再得到上传后的 ZIP 摘要和平台 ID。新 Runner 只读取规定文件。展示把 native 镜像映射改成 hybrid 后重新计算文件摘要的反例，说明业务校验补足了哈希。最后打开运行时间线，把“省下的构建时间”和“为导出、恢复和复核付出的时间”分开。结论只涵盖这组实验。

## 5 分钟

在三分钟讲述上增加两段现场复盘。第一段按下方 STAR 展示两个本地驱动的最小样本，解释为什么锁文件只能留在暂存区。第二段展示两次同树运行的回执，沿 run、attempt、job、artifact 四个层级核对。指出不同 Runner 的平台差异与网络负载可能影响结果。计算暖减冷的墙钟差，说明两类缓存同时改变，无法把整段差额归给某一项。最后说出三条限制。测试使用合成数据和 Mock，摘要依赖受信工作流，报告到期无法从摘要还原。后续如果做版本交付，才会讨论发布权限、签名及回滚对象。

## STAR 与追问

- **情境**　首次 Linux 集成完成运行检查后，导出阶段返回 Invalid cache blob。报告未上传。
- **任务**　找出异常文件的来源，同时保留对每个内容文件的摘要检查。
- **行动**　用 scratch 和一份极小文件在 Desktop 与独立构建器复现，看到 cache.lock 和 ingest-locks。将临时导出和发布目录分离，在测试里修改已导出的内容。
- **结果**　真实样本经筛选后通过，修改后的内容仍被拒绝。修复提交及后续运行见报告。

**为什么不缓存全部依赖？** 整个工作目录难以逐项审核。限制范围牺牲覆盖率，换来可列举的内容和确定的验证方式。

**验证器也在 PR 里，可信吗？** 它能发现意外错配，不能独立担保恶意改动。审阅工作流和从可信检出复核仍必要。

**有没有真的断开 GitHub 服务？** 没有。无命中是实测，异常输入是受控模拟，服务中断的处理属于策略。

## 双语简历素材

|方向|中文|English|
|---|---|---|
|AI Infra|AI 辅助个人实验，关联双模式 SDK 验证与三种运行镜像。|AI-assisted personal lab linking dual-mode SDK checks to three container targets.|
|DevOps|AI 辅助个人实验，在 Actions 实测依赖恢复和制品往返。|Measured dependency reuse and artifact round trips in an AI-assisted personal Actions lab.|
|平台工程|AI 辅助个人实验，设计按运行身份隔离的证据格式与独立消费者。|Designed per-attempt evidence and an independent consumer in an AI-assisted personal platform lab.|
|Python 后端|AI 辅助个人实验，用标准库核对收集摘要和归档业务约束。|Validated collection digests and archive semantics with Python in an AI-assisted personal lab.|
|AI 安全|AI 辅助个人实验，核对合成样本的审计计数、离线评测和报告数据范围。|Checked synthetic audit counts, offline evaluations and report scope in an AI-assisted personal lab.|
