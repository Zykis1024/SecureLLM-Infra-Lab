# 版本交付面试材料

## 30 秒

我在 AI 辅助个人实验中把 FastAPI 安全网关和评测工具组成三镜像集合。项目分别检查源码版本、分发摘要和容器实际行为，在临时 Registry 中跑了两个版本的来回切换，并保留了失败证据。

## 1 分钟

我先把应用、uv 根项目和交付展示统一到一条版本规则。普通 CI 会清理测试镜像，因此候选需要在独立生命周期里重新准备。我让同次构建的对象经过内容核验、OCI 传输和容器试运行。镜像按摘要取回，客户端检查层和配置，两个网关读取 OpenAPI，评测通过合成卷验证。授权只覆盖回环实例，私有包发布另有权限门槛。

## 3 分钟

先用一分钟说明目标。第二分钟展示 delivery.py 的 distribute 和 delivery_record.py 的 verify_manifest。说明为何共享源码不意味着共享镜像，为什么配置摘要和压缩层摘要各有职责。指出第一次验收在区分输入时做了错误的唯一性假设，展示修正用例。

第三分钟对照演练事件。第一轮 A、B、A 验证可计划切换，第二轮在 B 上使用错误的版本期望，先记录失败，再验证 A。解释各次选择都重新检查下载对象和合成业务。只报告本轮测量，完整数据见[实测](phase-4.6-report.md)。

## 5 分钟

前三分钟按上面的路径介绍。第四分钟展示 Actions 的两个制品。解释只读作业、受限缓存、独立下载、run 与 attempt 的边界。旧报告过期时需要重新验证，归档不能替代在线授权。第五分钟说明三包不存在全局提交事务，先写入单个对象不允许激活，按摘要恢复前须确认旧对象仍可获取。列出尚缺的独立审批、持久仓库和实际流量观测，说明为何没有发布。

## STAR 与追问

- 情境。Docker Desktop 上宿主可以访问回环仓库，引擎推送却连接失败。
- 任务。在不扩大监听范围的前提下核对三份镜像的内容和运行结果。
- 行动。先以小镜像复现实例，再将传输放到宿主。检查压缩层、解压后摘要、配置与新建容器，模拟首包响应丢失。
- 结果。两次最小传输获得相同摘要，第二次复用。完整演练验证了回退，代价是重新导出与加载，需要额外磁盘和时间。

**为何不直接使用 latest？** 它不能证明标签当前指向经过验证的原物。用清单摘要重新读取，并核验容器实际 ID。

**如何排查失败？** 先按首次失败区分依赖准备、镜像构建、描述符、版本探针和制品下载。核对 run 与 attempt，再查各自回执。不要用后续恢复掩盖初始错误。

**是生产回滚吗？** 这是隔离合成实验。进程内许可没有独立审核者，实验未写 GHCR，未操作生产流量。

## 中英文简历素材

|方向|中文|English|
|---|---|---|
|AI Infra|AI 辅助个人实验，验证两种网关与离线评测镜像的版本一致性。|AI-assisted personal lab validating two gateway profiles and an offline evaluation image.|
|DevOps|AI 辅助个人实验，在 Actions 的独立运行器复核交付报告。|AI-assisted personal project verifying delivery records on a separate Actions runner.|
|平台工程|AI 辅助个人实验，实现回环 OCI 分发与整组回退演练。|AI-assisted personal lab implementing loopback OCI transfer and coordinated rollback drills.|
|Python 后端|AI 辅助个人实验，校验虚拟项目版本、锁文件与 FastAPI 运行投影。|AI-assisted personal project reconciling Python metadata, a virtual lock root and FastAPI versions.|
|AI 安全|AI 辅助个人实验，复核合成请求、真实 NeMo 集成和版本恢复。|AI-assisted personal lab testing synthetic requests, NeMo integration and recovery across versions.|
