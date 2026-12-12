# Docker 项目讲解与面试复盘

以下是有 AI 辅助的个人本机工程实验。每段以可演示的事实为准。时间为讲解建议，长版包含现场读图与数据解读。使用前先复现并能解释所述步骤。

## 30 秒

我用 FastAPI 做了一个本机大模型安全网关实验。容器化时，最重要的问题是换一个开发目录还能不能跑。我把当前源码构建和历史镜像复现分开，用双网关和离线评测对照结果。实验能说明合成请求在这台机器上的行为，真实模型和生产吞吐尚未验证。

## 1 分钟

这个实验把同一批请求交给两种检查模式。Native 跑本地规则，Hybrid 另外走 NeMo Guardrails。为了排除模型随机性，后端使用确定性的 Mock。Dockerfile 分出两种网关和一个评测镜像，Compose 另加客户端和读卷任务。过去手动启动依赖特定历史镜像，现在新检出可以自己构建。我用 Git 提交、实际文件摘要和镜像 ID 跟踪运行的版本，并检查真实 HTTP、读卷结果和退出后的资源。复建出现过下载超时，我保留失败记录，重新核验了成功样本。这个过程也暴露出未来 CI 需要解决的网络和执行器问题。

## 3 分钟

先用一分钟沿[架构图](architecture.md)走一遍请求。FastAPI 提供明确的输入输出契约，模型适配层把模型调用和网关控制分开。对两个网关发送同类合成请求，观察正常回复和预期拒绝。额外的 SDK 事件用来证明 Hybrid 路径执行过。服务之间按名称访问，开发者则通过动态回环端口访问。

第二分钟打开 [Dockerfile](../Dockerfile)。多阶段构建让安装工具和运行文件分开。三个目标共用 Python 基础层，Native 无需安装整套 SDK。Evaluation 需要读取数据和写出结果，生命周期和网关不同，单独运行更容易检查退出和复现。展示只读根、临时目录和输出卷各自的作用。

最后一分钟打开[证据](../experiments/phase-3.7/)。Make 统一操作入口，Python 处理归属检查与状态。明确区分某个镜像是不是同一对象，和两个镜像对相同输入表现是否一致。展示复建时 ID 差异，再解释历史匹配 60 条与标签正确 50 条衡量不同问题。收尾说明新检出仍共用引擎，未验证空缓存 AMD64 环境。

## 5 分钟深入演示

1. **起点与问题**。切到[新检出指南](docker-fresh-clone.md)。解释旧版验证会清理临时构建，开发者没有手动启动所需的固定镜像。指出新检出内哪些文件不存在，以及为什么保留历史产物。
2. **构建与追溯**。展示目标输入、锁文件、实际安装清单和版本化引用。解释为何提交相同仍可能产生不同镜像，为什么仅按标签无法确定某个容器实际运行的版本。对照 15 与 67 个 Python 包。
3. **联调与回收**。展示双网关端口和健康结果，解释内部客户端为何还要独立测 HTTP。用两次状态说明 restart 与 recreate 的身份区别。展示手动服务运行时拒绝释放标签的结果。
4. **行为与评测**。查看两轮宿主对照，指出请求 ID 等动态字段的作用。解释无网络评测如何把结果传给只读 Reader，重新读取为何能降低同进程自证的风险。说明业务一致性不能证明分类全对。
5. **证据与取舍**。从验收矩阵定位一次原始超时和后续独立复建。讨论对缓存、平台与 Runner 信任范围的限制。说明现有 GitHub Actions 和本机综合验收分别覆盖什么，以及下一阶段如何拆分执行成本。

## STAR 案例

|主题|Situation|Task|Action|Result|
|---|---|---|---|---|
|多目标|网关与评测依赖不同|按角色交付|拆分构建器与目标|三个可独立核验的镜像|
|依赖隔离|SDK 引入额外包|保留轻量路径|分别同步默认与增强环境|可独立运行两套测试|
|Apple Silicon|宿主与容器系统不同|明确兼容边界|检查平台与运行清单|记录 Linux ARM64 样本|
|运行加固|应用需临时写入|限制可写范围|只读根与受限临时目录|网关和批处理可完成契约|
|生命周期|实例身份变化|验证恢复|重启、重建后检查健康|两种恢复路径有实际记录|
|动态端口|双网关共用内部端口|避免冲突|查询回环映射|使用各自地址验证|
|运维|多组脚本选项复杂|统一入口|Make 调用 Python CLI|75 个公开目标|
|并发|多个终端可能写同一状态|保护手动任务|目录锁、原子写和归属检查|并发测试和拒绝清理可查|
|新检出|缺少历史镜像引用|独立开发|按当前源码建立发布记录|可启动三种拓扑|
|归档|日志与提交易混淆|可追踪结果|先提交工具再按运行 ID 汇总|可回查源码树与实测结果|

## 双语简历候选

以下每条均适用于 AI 辅助的本地实验，避免增添生产经历。

|方向|中文|English|
|---|---|---|
|AI Infra|使用 AI 辅助开发三目标 ARM64 镜像，通过合成数据对照宿主与容器。|Built three ARM64 image targets with AI assistance and compared host and container behavior on synthetic inputs.|
|DevOps|在本机实验中借助 AI 统一 75 个 Make 入口，记录构建和回收证据。|Consolidated 75 Make targets in an AI-assisted local lab and recorded build and cleanup evidence.|
|Cloud Native|借助 AI 编排五种 Compose 角色，验证服务发现及跨任务读卷。|Validated service discovery and volume handoff across five Compose roles in an AI-assisted local lab.|
|Python Backend|通过 AI 辅助开发的 FastAPI 实验对照每轮 22 项 Native 与 24 项 Hybrid 契约。|Compared 22 Native and 24 Hybrid cases per round in an AI-assisted FastAPI lab.|
|AI Security|使用 AI 辅助的离线评测对照 60 条合成样本，区分历史一致性与标注正确性。|Compared 60 synthetic cases in an AI-assisted local evaluation, separating historical agreement from label accuracy.|
