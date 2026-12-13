# 面试讲解 · 从本机复现到 Linux 验证

以下为 AI 辅助开发的个人实验。各时长为讲解提纲，较长版本依次加入前面的演示。数据见[工具版本验收](phase-4.1-report.md)。

## 30 秒

我为一个 FastAPI 安全网关增加了 Linux 验收。开发机是 Apple Silicon，远端是 Ubuntu AMD64。我让两边用同一组 Make 命令，分别检查默认依赖和可选 NeMo SDK。两边默认 686 项、增强 704 项都通过了。容器实际运行范围仍限于 Desktop ARM64。

## 1 分钟

接着展示平台表。Mac 是日常开发和已有镜像基线，选 GitHub Actions 因为代码、审查和检查可以按同一 PR 追溯。Ubuntu AMD64 用于验证目标环境的解释器、Wheel 和工具。系统识别回答在哪里运行，能力探测回答此刻能做什么。举例说，Runner 能联系 Engine，项目仍只允许在已验证的 Desktop 路径管理镜像。

## 3 分钟

展示 [任务定义](../scripts/ops/tasks.py)。从 make setup 讲到 doctor-ci，指出原生扩展和解释器绝对路径使复制 Mac 环境不可取。make setup-all 另建增强环境。解释 GNU Make 3.81 和 4.3 共用薄入口的好处，再从 Runner 作业找到锁检查、默认与增强测试。最后展示事件数 0 与 100。模拟架构别名可以验证分支逻辑，真实安装和调用才能验证动态链接和 SDK 执行。

## 5 分钟

打开 [首轮记录](../experiments/phase-4.1/github-actions-validation.json)，指出 PR 头、基线与临时合并提交。画出 Desktop VM 和引擎，说明两个系统都能跑 Python 不代表 Ubuntu 可以复用本机固定镜像。展示新克隆第一次同步与重复同步的差别、缓存限制、未获取计费数据。最后说明为什么镜像交付必须有独立的制品来源、权限、回收与回退验收。若问生产经验，说明还没有真实推理或生产负载数据。

## STAR 案例

|场景 Situation|任务 Task|行动 Action|结果 Result|
|---|---|---|---|
|Mac 是已有环境|确认目标系统可运行|增加托管 Linux 检查|两端默认测试数一致|
|CPU 有多种名称|避免重复分类|统一别名并测未知值|amd64 和 arm64 分列|
|共享锁含原生包|验证安装|两端分别同步和 pip check|未改锁即可安装|
|系统 Bash 不同|保留系统入口|检查脚本语法并跑引导|3.2 与 5.2 通过所测路径|
|入口已有 75 个|支持平台命令|对照注册表和预演|81 个入口可核验|
|Runner 是新工作区|验证初始化|先预检、再准备两套环境|首轮 linux 作业 70 秒|
|SDK 依赖可选|确认执行|运行专项和双模式批次|18 项专项，Hybrid 100 个事件|
|未知平台风险|防止误报|模拟未知系统、工具缺失|覆盖失败返回，未声称真实故障|
|CI 失败恢复设计|不沿用旧提交结论|核对首个失败步骤并按来源重跑|设计讨论，本轮首轮检查未失败|
|样本来源不同|使结论可审查|记录树、事件、作业、限制|174 个矩阵条目|

## 简历候选

均需保留“个人实验，AI 辅助开发 / AI-assisted personal lab”限定。

|方向|中文|English|
|---|---|---|
|AI Infra|用双模式合成评测验证网关 SDK 路径|Validated gateway SDK execution with paired synthetic batches.|
|DevOps|在 GitHub Actions 绑定实际检出和测试证据|Linked GitHub Actions test evidence to the actual checkout.|
|Cloud Native|分开验证 Desktop ARM64 运行与 Linux 引擎可见性|Separated ARM64 container execution from Linux engine detection.|
|Python Backend|在两个平台复用同一锁验证默认与增强环境|Validated two Python environments across platforms with one lock.|
|AI Security|通过 18 项 NeMo 专项及事件统计验证策略执行|Verified policy execution through 18 NeMo tests and event counts.|
