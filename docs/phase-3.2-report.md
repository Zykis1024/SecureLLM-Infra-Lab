# Phase 3.2 · FastAPI Native 应用镜像验收

2026-12-12 · 分支 `infra/native-gateway-image` · 本机 ARM64 实测通过

Phase 3.1 基线 `0e344af`。正式构建源 `1f7af8325a65db3fdf5939388036b70c86629eb1`，生成清单时工作树干净。实验归档 `4211108`。后续提交只更新证据和说明，主线以 26 个输入的 SHA-256 核对。[PR #9](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/9) 记录最终 Head、检查和合并状态。首版 03e7df8 的 [默认环境 CI](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/48947126039) 通过，容器和增强环境由本机独立验证。

## 交付与构建

MacBook Air M5，24 GiB，macOS 27.2.1 arm64。本机 Python 3.12.15。Docker Desktop 4.102.0，CLI/Engine 29.10.1，desktop-linux，Linux ARM64，10 CPU，约 7.75 GiB，Compose 5.8.1，Buildx 0.39.0，docker 驱动，BuildKit 0.35.1。环境冒烟 14/14。

[构建定义和忽略策略](dockerfile.md)采用 Python 3.12.16 Slim Bookworm、构建时挂载 uv 0.13.1、锁定生产依赖、分层复制。仅包含运行文件与锁，未复制宿主 venv、数据集、临时身份、Git 或审计记录。阶段未更改 app、config、CI 和锁。正式运行以 UID/GID 65532、单 Worker、1 CPU、512 MiB、回环动态端口、零挂载完成，运行时临时注入合成摘要。

|指标|实测|
|---|---|
|基础镜像|python:3.12-slim-bookworm，摘要见[清单](../experiments/phase-3.2/build-manifest.json)，210791854 字节，4 层|
|构建上下文|26 文件，199885 字节内容总长|
|首次和复建|83.750 秒与 0.157 秒，0 和 5 步报告 CACHED，均退出 0，底层已有基础镜像|
|正式镜像|`securellm-gateway:native-1f7af8325a65` 与 `securellm-gateway:native`，230455670 字节，9 层|
|验收 ID|`sha256:f246f54560b48d7c8876092c440e8977c9a02fb0a182c99660357f32bb9b9084`|

## 真实请求与审计

[两轮逐项对照](docker-behavior-parity.md)各 22/22，每轮每端有 19 个聊天请求、75 条 v2 事件。公开健康检查、Swagger 文档、OpenAPI、普通中英文、末条消息、邮箱及编号脱敏、输入和输出拒绝均通过。缺少认证返回 401，非法 JSON 400，参数错误 422。3 秒额度窗口中同身份先 200 再 429，第二个身份独立，原身份窗口后恢复。校验请求 ID 唯一性、事件顺序、状态、动作和稳定字段，事件未包含测试密钥、摘要或所检查的样本文本。完整数据见[归档](../experiments/phase-3.2/)。

在未发布端口的独立容器中，缺失、空、格式错误的注册表、非法限额与 Hybrid 请求分别返回 auth_config_missing、auth_registry_empty、auth_config_invalid、rate_limit_config_invalid、nemo_dependency_missing。五次均以 1 退出，未进入启动完成状态。正常停止均有关闭记录、退出 0、无 OOM。重启同容器首次 HTTP 为 631.149 ms，Healthy 为 1222.340 ms，原身份 180 秒额度窗口内重新获准。删除重建后重新检查服务。临时端口确认释放，标签查询无剩余容器。

## 启动与资源

从调用 create 前的单调时钟起，含 CLI 返回、检查和轮询开销。健康调度和 HTTP 独立测量。下表均为毫秒，三行独立新建，重启不计入。

|样本|创建完成|Running|首次 HTTP 200|Healthy|
|---|---:|---:|---:|---:|
|1|62.890|145.109|702.364|1292.572|
|2|60.003|138.954|690.287|1269.543|
|3|33.062|106.122|655.664|1235.631|
|最小|33.062|106.122|655.664|1235.631|
|中位|60.003|138.954|690.287|1269.543|
|最大|62.890|145.109|702.364|1292.572|

第三次新建容器使用 docker stats --no-stream。在空闲、10 次间隔请求期间、请求后，CPU 为 0.22%、1.19%、0.32%，内存读数均约 37.60 MiB，PIDs 均为 1。网络接收/发送由 2200/916 增至 8140/6880 字节，块读写显示为 0。折算值继承 CLI 精度，未测峰值、吞吐或尾延迟。

## 自动化与复核

[构建、检查和验收脚本](../scripts/docker/)实测通过。Bash 语法、Ruff 检查与格式通过。工具离线 34 项。默认环境由 339 增至 359，含增强集成由 357 增至 377，NeMo 专项 18 项属于增强集合。锁定 74 包，两环境 uv pip check 分别验证 24、71 包。历史数据集 60 条，摘要 6f27470e6c9041f37e1dfa34194e14d0e3f6fc28537e01678dc7b719085d13a3，Phase 2.6 双轮记录与分数仍一致。

## 过程问题及限制

1. GitHub 插件读私有仓库返回 404，改用已认证的 GitHub CLI 核对仓库、账号及权限。官方 uv 摘要查询首次审批超时，重试后成功。
2. 离线预检有 3 项错读 stdout，修改为断言 stderr，复测全部通过。没有放宽应用拒绝规则。
3. 额外构建历史查询未成功，改用明确标签 inspect 核对两个引用。逐层比较时本机 awk 表达式报错，改用 Python 后确认首次 ID 已不能由引擎检索。两次构建 ID 不同，无法证明文件层逐一相同，也未将复建耗时当作完全冷构建。
4. 仅本地 Native Mock，非真实推理。未构建 Hybrid、Compose 或评测镜像，未完成生产秘密管理、系统性加固或高负载测试。没有镜像远端发布。3.3 可在该基线上评估多阶段、缓存挂载、Linux ARM64 NeMo 分发包、体积及复现性。
