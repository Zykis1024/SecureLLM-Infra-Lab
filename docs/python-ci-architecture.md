# Python 持续集成架构

开发者在仓库根目录用 `make setup` 和 `make ci-fast` 获得反馈。需要完整回归时先 `make setup-all`，再 `make ci-full`。本地 Full 在一个工作区依次运行各层，可用于改动中的调试。托管运行额外要求干净检出。两条路径都复用 [固定计划](../scripts/ops/tasks.py)。

## 从两个独立入口到一个完整结论

[调用者](../.github/workflows/ci.yml)保留全部 PR、push main 和手动事件。原[平台工作流](../.github/workflows/platform-compatibility.yml)保留手动入口并供同一提交调用。自动事件只从一个入口启动。无需设置新的手动参数，两种手动入口都运行 Python Full，只有 CI 总入口接续[镜像构建与最终汇总](docker-image-build-ci.md)。原来的 check 与 linux 独立结论已由四个 Python 作业接替。迁移前查询的 main 未列出必需检查，未改仓库设置。已有使用方若依赖旧名称，应核对最新 Checks。详见[覆盖迁移表](../experiments/phase-4.2/coverage-mapping.json)。

```mermaid
flowchart LR
 P[任意目标 PR] --> C[CI]
 M[push main] --> C
 D[手动] --> C
 D --> W[Platform compatibility]
 C --> W
 W --> F[fast]
 F --> A[default]
 F --> B[enhanced]
 F --> G[Python Quality Gate]
 A --> G
 B --> G
```

三个执行 job 各自在 Ubuntu 24.04 取出源码，检查 Linux x86_64、GITHUB_SHA、Python 3.12 和 uv 0.13.1。fast 与 default 上限 10 分钟，enhanced 为 15 分钟。按事件和 ref 分组取消旧 PR 运行，手动调用与 PR 分开。汇总不检出源码，3 分钟内只读上游 outputs。作业间不传虚拟环境，不上传原始测试内容。

```mermaid
flowchart TD
 L[uv.lock 同一份声明] --> A[默认同步]
 L --> B[双环境同步]
 A --> C[ci-fast · 平台与工程契约]
 A --> D[ci-default · tests]
 B --> E[ci-enhanced · tests 和 integration]
 E --> H[数据及双模式对照]
 D --> J[默认集合摘要]
 E --> J
```

## 运行证据

[ci_suite](../scripts/ops/ci_suite.py)在对应解释器收集 pytest 事件。非零进程状态由运维层保留。每文件下限来自[清单](../scripts/ops/ci_inventory.json)，新测试应同步评审清单。收集与执行集合必须相等，不允许跳过或过滤。默认和增强中的 tests 按排序后 nodeid 的 SHA-256 对比。仅记录摘要，不能排除同名用例内部语义发生变化，仍需 review。

[ci_report](../scripts/ops/ci_report.py)执行固定的 Make 目标并验证原子写入的结果。成功后才写回执。GITHUB_STEP_SUMMARY 给人阅读，GITHUB_OUTPUT 只传最小字段。CI_RECORD 用于事后核对。动作和安装失败时查看最早失败步骤，再按对应任务重现。网关真实 HTTP 与镜像构建不在本次远端作业中。

```mermaid
sequenceDiagram
 participant J as 执行作业
 participant M as Make 与 CLI
 participant S as 本地摘要
 participant G as 门禁
 J->>M: 运行指定计划
 M->>S: 原子写入每项结果
 S-->>J: 校验计划及来源
 J->>G: receipt 与真实 job result
 G->>G: 检查身份、树、尝试次数和集合
```

## 官方语义核对

2026-12-13 查阅 GitHub 文档。工作流本地路径和作业依赖见[工作流语法](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)，重跑与调用者上下文见[可复用工作流](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations)。汇总依据 [needs 上下文](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts)和[状态条件](https://docs.github.com/en/actions/reference/workflows-and-actions/expressions)。汇总页和输出分别使用[工作流命令](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)中的不同环境文件。PR 检出按[事件参考](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows)核对，并以每次日志值为准。

## 4.4 衔接

Fast、默认和增强均收集容器调度离线测试。总工作流在 Python gate 之后使用 setup-all，增强解释器负责真实宿主参考。独立 Python 运行不能替代[容器验收](docker-container-integration-ci.md)。

## 4.5 行为

三角色随 Python 回执移交完整计数与步骤耗时。手动单跑 Python 不上传外层报告。 见[作业图与复验](ci-artifacts-and-evidence.md)和[缓存策略](ci-cache-strategy.md)。

## 4.6 交付测试

fast、默认与增强集合均收录 tests/test_delivery.py。ci_inventory.json 单独记录文件计数。默认环境可以检查离线契约，真实容器由 Docker 作业调用增强解释器。
