# 面试讲解与简历素材

这是个人 AI 辅助工程实验。描述本人能够从仓库和 Actions 复核的事实，避免将其写成生产履历。

## 30 秒

我为一个使用 Mock 后端的 FastAPI 网关增加了容器集成 CI。三种镜像构建两次，使用第二轮实际镜像启动五类 Compose 服务。流水线要看到请求一致、离线结果能复现、资源回收成功，才给出通过结果。

## 1 分钟

先讲三类消费者。两个网关分别运行基础和增强模式。第三种镜像承担内部客户端、离线评测和只读复核。构建与运行放在同一作业，核对引擎实际镜像 ID。每条访问路径有 92 个用例位置，含单服务和双服务重复覆盖。用 60 条合成数据检查批处理。最后用独立汇总作业拒绝缺少运行证据的提交。

## 3 分钟提纲

- 第一分钟画出 fast、默认和增强、Python 汇总、Docker、最终汇总。解释 PR 检出与主线重跑。
- 第二分钟追踪一个 Hybrid 样本，展示宿主参考、动态回环、内部服务名和审计增量。说明 24 个位置含两项 NeMo 专用场景。
- 第三分钟讲下方额度冲突案例。用[证据](../experiments/phase-4.4/README.md)展示修复前后，区分离线替身和真实容器。

## 5 分钟扩展

前面三分钟后，再用一分钟画出普通 down 留卷、第二轮另写、reader 复核、最终回收。最后一分钟讨论共享缓存、单引擎和外部硬取消的限制，以及未来制品留存需要的数据边界。

## STAR 与调试

**情境**　单轮集成通过，但原有 current 第三轮流量检查出现状态断言失败。**任务**　保留重建后的业务检查与原有 1 次/3 秒限流约束。**行动**　从 parity 的断言回溯到 traffic 与重建探针。两个独立 Suite 都从 case-0 开始，在同一窗口消费同一份额度。重建探针改用原有专属合成身份，增加离线回归并在受管流程重新运行。**结果**　以[回归记录](../experiments/phase-4.4/regression.json)为准。原始断言没有保存响应码，不能声称捕获了特定状态。

**追问一**　为什么不增加等待时间？额外睡眠会拖长流程，专属合成身份直接消除不同检查间的共享额度。

**追问二**　如何证明质量门拒绝错误结果？早停和临时错误摘要在本机真实执行，缺失字段、失败收尾和旧 attempt 由离线测试覆盖。首次远程配置错误也实际触发了拒绝。

**追问三**　为什么没有给出性能提升比例？实验混合共享缓存和不同原生硬件，无法推出服务吞吐或成本变化。缓存发布、真实推理与生产部署没有在本阶段执行。

## 中英文简历候选

以下每条使用时标注“AI 辅助个人实验 / AI-assisted personal lab”，按实际能复述的职责选用。

|方向|中文|English|
|---|---|---|
|AI Infra|在双架构上核对三种镜像和五类消费者，验证双模式离线复现。|Verified three images and five Compose roles on two native architectures, including offline evaluation replay.|
|DevOps|扩展六作业 CI，以实际检出和运行轮次核对构建、集成与清理。|Extended a six-job pipeline with checkout-bound integration and cleanup checks.|
|平台工程|统一 Make 入口与项目级资源回收，验证独立克隆重复运行。|Added Make entry points and scoped cleanup, then repeated runs from clean clones.|
|Python 后端|对照宿主、回环与容器内 FastAPI 请求，复核响应和审计分组。|Compared FastAPI responses and audit groups across host, loopback and internal clients.|
|AI 安全|在合成数据上区分 NeMo 规则契约、标签匹配与模型调用。|Separated NeMo rule conformance, label agreement and mock calls on synthetic data.|
