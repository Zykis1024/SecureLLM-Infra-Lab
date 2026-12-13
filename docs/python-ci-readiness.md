# Phase 4.2 设计建议 · Python Continuous Integration & Automated Quality Gates

本页记录 4.1 时的设计建议。实际实现见[分层 CI](python-ci-architecture.md)与[验收](phase-4.2-report.md)。

具备启动条件。先保留已有 CI 作为对照，确认新版不会缩减测试范围，再消除两个工作流重复执行的检查。正式修改另立 PR。

|拟议 Job|对象和命令|通过条件与反馈|
|---|---|---|
|quality|PR 与 main，setup、doctor-ci、check|锁、依赖、Ruff、格式、编译与 Shell 各自可定位，失败直接阻止后续重任务|
|default|PR 与 main，独立 setup 后 test|默认用例无需 Docker 或增强包；警告按错误处理|
|enhanced|main、必要 PR，setup-all、doctor-python、test-enhanced|覆盖 NeMo 集成；需要单独诊断时再用 test-nemo|
|evaluation|完整验证，复用 verify-python 的 dataset、reproduce 与 SDK 采样|核对历史输入及双模式计数；先评估抽取专用目标，避免重复整套 pytest|

快速路径优先 PR 反馈，完整路径保留主线及合并前必要回归。先维持 3.12，一旦承诺其他解释器版本，再按可安装 Wheel 和维护预算设计 Matrix。拆分 Job 会重复初始化和计费，先量化重复安装、排队和实际执行时间，再决定合并短任务。当前 10 和 15 分钟作业上限可作初值。对 PR 按 ref 取消旧任务，对交付类操作另行设计串行策略。

设计验收包含真实成功运行、受控失败的非零传播、失效锁的拒绝、无意外修改、明确跳过原因与最新 SHA 绑定。临时平台问题按原因有限复跑，测试错误修复后用新提交验证。费用数据暂不可得，按作业时长与触发频率评估，避免额外付费机。后续按 OS、架构、Python、uv、锁摘要分缓存；制品只上传经过筛选的摘要，设保留期。4.3 在质量门之后单独核验 Linux Engine。当前不发布、不部署。
