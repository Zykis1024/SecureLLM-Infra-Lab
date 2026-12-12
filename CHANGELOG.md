# Changelog

按阶段记录工程变化。阶段号与 Python 包版本分别管理。这里没有创建正式 Release 或版本标签。

## Unreleased

### 2026-12-13 · Phase 3.5

- 用 Compose 编排 Native、Hybrid、离线评测、只读复核与临时客户端。复用原镜像和加固策略。
- 增加 93 项离线检查，以及服务发现、跨容器 HTTP、定向替换、卷持久化与资源实验。[验收记录](docs/phase-3.5-report.md)。

服务编排按[路线图](docs/docker-roadmap.md)推进。

## Phase 3.4 · 2026-12-13

- 引入两套运行配置和实际容器字段校验，隔离评测写入与复核挂载。镜像输入不变。
- 新增 76 项离线检查，记录三目标 ARM64 双配置行为、生命周期和资源测量。
- 归档 [CycloneDX 1.6 与实验数据](experiments/phase-3.4/)，补充[运行手册](docs/docker-runtime-security.md)及决策记录。

## Phase 3.3 · 多阶段镜像

- 新增 Native、Hybrid 和 Evaluation 三个构建目标，拆分运行依赖、评测组和构建工具，保留原 Native 脚本入口。
- 新增来源核验、离线 SDK 探测、双模式对照及缓存与独立复建工具。评测 CLI 支持无 Git 镜像内的构建记录，历史数据保留。
- [实验归档](experiments/phase-3.3/)覆盖 ARM64 环境、15/67/67 个分发包、启动资源、双轮评测和独立构建。[报告](docs/phase-3.3-report.md)区分行为复现与制品标识。

## Phase 3.2 · Native 应用容器化

- 新增固定摘要的 Dockerfile、默认拒绝的构建上下文、三条本地脚本和离线回归。
- 归档[两轮 HTTP 对照与启动测量](experiments/phase-3.2/)，补充[验收说明](docs/phase-3.2-report.md)、架构决策和学习资料。
- 保持既有应用与锁文件不变。只在本地加载 Linux ARM64 镜像。

## Phase 3.1 · Docker 环境基线

2026-12-12 增加只读环境检查、隔离容器冒烟测试和 14 项离线测试。Linux ARM64 完成两轮验证，默认依赖通过临时容器导入检查。[验收依据](docs/phase-3.1-report.md)。

## Phase 2 · 安全网关

2026-12-12 在 main 集成 [六个阶段](docs/git-integration-plan.md)。

|阶段|变化|兼容性说明|
|---|---|---|
|2.1|处理全部输入消息，允许、脱敏或拒绝|输入拒绝返回 403，不再调用后端|
|2.2|独立检查完整回复，新增固定回复测试|拒绝输出时不交付模型生成内容|
|2.3|启动时加载版本化 YAML，关联请求 ID、结构化审计|日志只保留受控元数据|
|2.4|Bearer 认证和按身份滑动窗口，审计 v2|聊天客户端必须携带凭据，未认证 401，超额 429|
|2.5|可选 IORails 输入与输出检查，混合模式审计 v3|默认 native，无需安装 NeMo|
|2.6|60 条预标注样本、双模式评测、SVG 与原始观测摘要|命令行工具使用独立新目录|
|2.7|保留原始提交集成，重跑测试与实验，整理文档|保留既有 main CI，未更改 API 和锁文件|

[集成验证](docs/phase-2.7-report.md)分别通过 325 项默认、343 项增强测试，含 18 项专项。四组回环测试复验通过。两轮实验共 240 次执行，原生 50/60、混合 60/60。十条差异全部对应教学标记。适用范围为本地非流式 Mock 与合成样本。

## Phase 1 · 初始网关

[67816bb](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/67816bb) 建立 FastAPI 入口、健康检查、聊天请求校验、Mock 接口、错误响应与测试基线。当前装配职责见 [create_app](app/factory.py)。
