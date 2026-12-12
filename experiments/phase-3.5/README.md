# Compose 3.5 · 2026-12-13（上海）

执行 `./scripts/docker/compose.sh verify`。环境和版本见 environment、baseline、image-provenance。原始观测只在忽略的 `artifacts/phase-3.5/<run_id>` 中。复核时使用同一组镜像和工具版本。项目名、端口、容器、实验 ID 与时间会变化。

- compose-configuration 含七种选择和脱敏配置。服务名连接配置与 service-inventory，镜像引用连接来源。run_id 为项目名末段。服务的首次 ID、重建结果与最终停止结果分开记录。
- runtime-validation 中 template 从 0 索引 expected_equals_observed，网络项的 <project> 用同一观察的 project 代入。按容器 ID 关联实例。process 表示额外执行进程核验。未保存原始配置环境。
- network-validation 的 health_only 表示重建后仅做服务发现和探活。behavior-parity 按项目、模式、轮次记录归一化 HTTP 和审计检查，历史摘要见 [3.4](../phase-3.4/behavior-parity.json)。按服务比较单、双两组相同轮次。
- evaluation-validation 按执行顺序记录作业。四个 run 依次对应 native、hybrid、first、second。volume-persistence 仅保存与卷内文件相等的导出摘要。
- startup-measurements 在创建前起算到各状态，stop 单独计时。lifecycle-measurements 记录定向操作耗时，lifecycle-validation 含整组时间。单位 ms。resource-observations 记录 CLI 快照换算的字节、CPU 百分数和任务数。performance-summary 按模式汇总，差值为 Compose 减独立 Docker。
- cleanup-validation 核验各项目最终无容器、网络和卷。见[验收摘要](validation-summary.md)。
