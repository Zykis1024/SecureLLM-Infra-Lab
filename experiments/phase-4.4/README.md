# Phase 4.4 容器集成实验

工具提交 [3c008d4](https://github.com/Zykis1024/SecureLLM-Infra-Lab/commit/3c008d4a4b099da9c104f77014fd9bc67269b4ef) 基于 f3939e0。[PR #19](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/19) 的[工具版运行](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49060486932) 实际测试 32c5f52，与工具提交同树。最终文档头及正式合并的结果在 PR 另记。

- [Linux](linux.json) 保存一次 Ubuntu AMD64 事件、步骤和运行观测。[ARM64](arm64.json) 保存本机、独立克隆、故障恢复后三次完整观测。主机字段仅列平台、版本和资源概况。
- 每次 integration 或 runs 下的 details.rows 是两轮构建，projects 是三种网关拓扑和独立卷项目。第二轮 image_id 应匹配每个 images 映射。requests 保存三路对照、HTTP 用例和审计计数，ready 是创建起点的累计时间，jobs 是短任务，volume.samples 是实际结果。ID 仅指镜像、提交、CI 和合成实验。未保存客户端身份、临时配置和原始日志。
- [失败与恢复](failure-recovery.json) 区分实机、首版缺陷与离线模拟。[回归](regression.json) 中专项属于已有套件的子集。时间使用单调时钟毫秒，构建含加载，外部与内部含校验，窗口等待与调度另占时间。宿主复跑共享引擎和缓存，不推断冷启动或账单。
- [清单](manifest.json) 不自引用。离线校验会核对集合、摘要、来源、运行分组、固定用例和结果、复现与清理。它不能证明提交者身份，也不会重新发 HTTP 请求。

从仓库根目录运行 `python3 experiments/phase-4.4/verify.py`。复现实机部分使用干净工具检出和本机引擎，依次运行 `make setup-all`、`make ci-full`、`make ci-container-integration`，再于另一个干净克隆重复。受管 Mac 回归另需已有历史对象，并用 `make build-current doctor-current verify-current` 和 `make verify-historical` 验证。新检出的实验 ID、端口和耗时应独立观测。

[工程报告](../../docs/phase-4.4-report.md) · [运行契约](../../docs/container-integration-contracts.md)
