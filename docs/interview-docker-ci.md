# 个人项目讲解 · Docker 镜像 CI

所有材料均来自 AI 辅助个人实验，建议先读[实际样本](phase-4.3-report.md)，现场按证据回答。

## 四种时长

- **30 秒**。我把一个 Python 网关的三个正式镜像接入 GitHub Actions。构建前核对 Python 测试使用的提交和文件树，构建后检查依赖、运行身份和来源，再汇总决定这次变更能否继续审核。
- **1 分钟**。补充平台差异。Mac 继续使用 Desktop ARM64。Ubuntu 通过独立入口约束本地引擎和 AMD64。用三个显式 target 避免只构建最后一层，在同一作业共享层。镜像仅在本机加载，探针禁网。
- **3 分钟**。打开 [DAG](docker-image-build-ci.md)，沿 fast、两套环境、Python gate、Docker 和总 gate 解读一次 PR。说明 merge ref、tree、attempt 对齐，演示故障样本和构建时长，解释单作业和矩阵的成本。
- **5 分钟**。再打开逐目标证据，比较包、文件、层和 ID。说明 Mac 差异定位、回收边界、合并后重新构建的必要性、哪些结论不能推广到生产。最后说明如何在下一阶段复用已验证的本地 ID。

## STAR 复盘

**情境**。旧运维流程面向 Desktop。首次对网关做字段投影时，Docker 模板访问缺失的 Entrypoint 失败。
**任务**。兼容网关缺省入口，同时拒绝评测入口错误。
**行动**。将可选配置改用 index 读取，按目标校验空入口或 python -m evaluation，分别用已有真实镜像核验，增加错误配置单测。
**结果**。两类入口均可检查，三种目标在工具版 PR 上完成两轮构建。另一次临时锁文件缺失属于受控实验，不能当作真实生产事故讲述。

## 追问

- **为何不用镜像仓库？** 同一作业能完成全部验收，减少长驻凭据、传输与留存面。代价是其他作业不能直接复用当前 daemon。
- **怎样证明检测有效？** 用实际 gate 脚本测试旧 attempt、漏项和取消，另对 Buildx 与已加载镜像分别进行一次受控失败和正常恢复。
- **是否生产就绪？** 只覆盖本阶段的构建与镜像契约。远程请求验证、发布和平台强制策略需独立证据。

## 可选择的简历素材

|方向|中文|English|
|---|---|---|
|AI Infra|构建并核验基础、NeMo 增强和离线评测三种镜像，验证 Linux AMD64 与本地 ARM64 路径。|Built and verified three gateway and evaluation targets on hosted AMD64 and local ARM64 engines.|
|平台工程|复用提交暂存逻辑和统一 Make 入口，按目标追踪来源与依赖。|Reused commit-based staging and Make entry points to trace source and dependencies by target.|
|DevOps|连接 Python 与 Buildx 作业，通过同一次运行的结果校验和独立汇总阻断不完整检查。|Linked Python and Buildx jobs using attempt-bound receipts and an aggregate CI check.|
|Python 后端|用 pytest 覆盖实际工作流判断、命令构造、内容契约及失败传播。|Tested workflow decisions, image contracts and failure propagation with pytest.|
|AI 安全|为合成数据实验隔离网关与评测内容，使用禁网探针核验运行身份和 SDK。|Verified runtime identity and SDK boundaries with isolated probes in a synthetic-data lab.|
