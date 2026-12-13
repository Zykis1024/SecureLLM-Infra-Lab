# 从一次 PR 读懂 GitHub Actions

## 当前运行方式

[PR #17 工具运行](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49053487743) 由 CI 调用同提交的平台工作流。先看最早失败的作业和步骤，再查看 Job Summary 的复验命令。汇总只通过同一次尝试的三份回执。见[当前架构](python-ci-architecture.md)。

## 4.1 历史示例

打开 [PR #16 的兼容性作业](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49047720133/job/150869074048)，再对照[工作流](../.github/workflows/platform-compatibility.yml)。先读事件，再读检出，最后核对各步骤结论。

1. **Workflow 与 Event**。目标为 main 的 pull_request 验证候选合并结果，push 到 main 后重验实际主线。workflow_dispatch 留给按需重验。原 CI 对 PR 的目标分支没有额外限制。
2. **Job 与 Runner**。linux 在 ubuntu-24.04 上执行，超时 15 分钟。另一份 CI 的 check 独立运行，超时 10 分钟。各自按 ref 做 concurrency 分组，新提交可能取消同组旧运行。
3. **Step 与 Action**。uses 指向固定提交的 checkout 和 setup-python。前者取出代码且不保存凭据，后者准备 Python 3.12。run 步骤通过 Bash 执行安装和 Make 命令。失败时从最早的非零步骤向下查，后续跳过不可算通过。
4. **Context 与 Environment**。从事件上下文取 PR 两个端点，经命名环境变量传入 Shell。在 push 中这两项可为空。对比 HEAD 和 GITHUB_SHA，防止拿错报告。permissions 只给 contents 读取权限。
5. **结果**。打开 Checks 查看日志与结论，按作业号读取经过筛选的检查。平台自带作业页面和项目自定义 Job Summary 是两个层次。本阶段没有自定义摘要写入、Artifact 上传或依赖 Cache 共享。将来可用短摘要链接到可追溯制品，缓存按平台和锁隔离。

[原有检查对照与资料](ci-engineering-baseline.md) · [失败排查](ci-troubleshooting.md)

## 镜像 CI 的两个结果出口

Platform compatibility 手动入口只运行 Python。完整 CI 还用 workflow_call 输出把已核对的身份交给 Docker，再由无检出的 CI Quality Gate 对照两项直接依赖。失败时从最新正式事件的首个错误读起，详情见[调用与执行图](docker-image-build-ci.md)。
