# 选择验证路径

|用途|当前检出|历史复现|一次性试验|
|---|---|---|---|
|来源|干净 HEAD 与各目标输入|原始固定镜像和历史清单|当前已提交字节|
|准备|make build-current|原环境已有正式镜像，make build 只核验复用|make dev-check|
|检查|make doctor-current|make doctor-historical|试建中执行|
|手动网关|make up-current-native、up-current-hybrid、up-current-dual|make up-native、up-hybrid、up-dual|无常驻入口|
|集成与评测|make integration-current、make evaluate-current|make integration、make evaluate|在试建流程内验证|
|总验收|make verify-current，另可选 make verify-final|make verify 或 make verify-historical|只验证临时产物|
|回收|make down 后可 make clean-current|make down，保留历史引用|自动回收试验标签|

原有 make doctor、make images、make build、make inspect、make compose-validate、make verify-compose 都保留历史语义。新检出无需运行这些历史命令才能使用当前模式。两种实验都使用仓库内的版本化合成数据、历史业务期望和策略文件。当前模式无需引擎持有旧实验镜像。

## 一次只管理一个手动项目

新的启动动作明确选择镜像模式。status、health、ports、logs、stats、restart、recreate、down 根据状态中的管理器和发布号跟随当前选择。改变模式先 down。状态损坏或归属不一致时保留现场。旧 compose.sh 创建的手动项目用该入口停止，Make 项目使用 make down。

[目录锁](idempotency-and-concurrency.md)约束同一工作目录内的管理命令。两个检出使用独立目录、发布号和项目 UUID。Docker Engine、基础层和构建缓存仍可能共享。运行 verify-final 期间请等该检出的锁释放。涉及提交变更时建议先停止手动服务。
