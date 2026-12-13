# 从镜像验收到容器集成

Phase 4.3 的 [构建作业](docker-image-build-ci.md) 已能核对 Linux Engine、Buildx、三目标来源与实际内容，详见[实测报告](phase-4.3-report.md)。

## Phase 4.4 已实测

在同一 daemon 中保留第二轮镜像，网关、内部访问与离线卷检查见[集成说明](docker-container-integration-ci.md)。临时引用随任务回收，受管与历史对象独立。

## Phase 4.5 研究建议

先比较依赖与构建层的冷暖代价，按提交来源、平台与锁隔离。明确证据白名单和保留期限后再考虑制品上传。当前没有发布或远程缓存。
