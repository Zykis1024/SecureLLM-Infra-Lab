# Phase 4.3 准备评估

当前 Python 作业能验证 Linux 的安装、评测与检查结果。镜像流水线应在质量门成功后使用相同的源码和锁。以下为待办设计。

1. 在独立 Ubuntu 环境验证本地 Engine、Buildx、磁盘和架构。现有管理脚本限制为 Mac Desktop，先设计隔离的 Linux 接口并保留原有范围限制。
2. 对 native、hybrid、evaluation 各自审查构建上下文、基础索引摘要、目标子清单和 Wheel。先证明 AMD64 构建及来源，再评估 ARM64。
3. 保存提交、树、构建输入和镜像 ID。比较文件和依赖时另列层与摘要差异。后续集成验证健康、权限与受控回收。
4. 不依赖个人历史镜像或本机缓存。保留本机复现入口，按作用域回收本次对象。镜像推送、标签和发布权限另行评审。

本轮无远程 Docker 构建和发布。下次在 Mac 使用 Current 时，从干净主线运行 make build-current 与 make doctor-current，确认来源匹配再继续。
