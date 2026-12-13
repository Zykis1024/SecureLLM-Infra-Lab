# Phase 4.3 · 工具提交的不可变样本

从仓库根目录运行 `.venv/bin/python -B experiments/phase-4.3/verify.py` 离线核对文件集合、SHA-256、来源和目标关系。manifest.json 只覆盖四份数据文件，自身、验证器和说明由 Git 管理。禁止用未来的最终 SHA 覆盖本样本。

- linux.json 取自 [PR #18 的第一次 CI](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49056683301)。run 为 GitHub 作业投影，python 为三条 CI_RECORD，docker 为 Docker Build CI 的 ci-docker-repro 结果。单位为毫秒和字节。实际 checkout 见 identity。
- arm64.json 来自同树开发头的 make ci-docker-repro，diagnostic 为追加两轮 --metadata-file 与 image inspect --platform linux/arm64 的定向投影。config 为 null 表示没有独立配置摘要。settings 为选定字段哈希。
- faults.json 记录 Mac 在独立临时上下文完成 stage 后移除其中的 uv.lock，及仅在 config 传入错误预期平台的结果。用 check 调用 ci-docker-build 捕获退出码，撤销临时替身后正常复跑。
- regression.json 包含改动前 Python、历史异常、稳定检出历史复测、current 受管构建与验收，以及独立克隆的结果。current 有额外的 build-current 和 doctor-current，和随后的 verify-current 16 步分开计数。
- 复验需干净检出本报告中的工具头，执行 make setup-all、make ci-full、make ci-docker-repro。Mac 历史与受管 current 回归另需已有项目环境和原始引用。原始运行使用共享缓存。相同工具提交的不同事件、时间和引擎可能产生不同 ID 和耗时。

[样本解释和局限](../../docs/phase-4.3-report.md)
