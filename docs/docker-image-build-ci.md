# 从 Python 测试到三个可检查的镜像

自 4.4 起同一个 Docker 作业执行 [ci-container-integration](docker-container-integration-ci.md)，以下独立构建命令保留用于诊断。最终 gate 还要求运行与清理字段。

[总工作流](../.github/workflows/ci.yml) 在 PR、push main、手动 CI 上验证同一份检出。单独手动运行 [Platform compatibility](../.github/workflows/platform-compatibility.yml) 只覆盖 Python。

```mermaid
flowchart LR
  E[CI] --> F[fast]
  F --> D[default]
  F --> H[enhanced]
  D --> P[Python Quality Gate]
  H --> P
  F --> P
  P --> B[Docker Build CI]
  B --> Q[CI Quality Gate]
  P --> Q
```

check 调用的工作流仍保留四个作业。validate 步骤只在既有三项结果、角色、提交、树和默认收集集合都正确时导出一条记录。gate 映射到 workflow_call.outputs.receipt，docker-build 经 needs.check.outputs.receipt 接收。入口检查工作树、实际 HEAD、tree、运行号、尝试次数和架构。最终 quality 无需检出，直接依赖 check 和 docker-build。两项均成功且回执同源、目标完整、ID 有效且互异、清理完成才成功。全部测试见 [Python 契约](../tests/test_ci.py) 和 [镜像契约](../tests/test_image_ci.py)。

```mermaid
flowchart TD
  A[PR Head 与 Base] --> M[测试合并提交]
  M --> T[Python checkout 和 tree]
  T --> V[传递验证记录]
  V --> R[Docker 重新检出与比对]
  R --> J[最终 gate]
  J --> C[普通合并]
  C --> N[push main 新提交重新执行]
```

## 本机复验

从干净检出准备 Git、Python 3.12、uv 和 Make。前两步无需 Docker。之后需要项目所支持的本地引擎、Buildx、公开基础镜像索引和可用的依赖来源。锁定验证工具使用 make setup 的默认环境。不要在执行期间提交、切换分支或修改源文件。

```bash
make setup
make test-docker-ci
make ci-docker-preflight
make ci-docker-build
make ci-docker-repro
```

单轮与双轮独立，正常复现实验可直接选双轮。每个入口由 [任务表](../scripts/ops/tasks.py) 注册，调用 [image_ci.py](../scripts/ops/image_ci.py)。若需要本地机器可读记录，在准备好环境后运行 `.venv/bin/python -B -m scripts.ops ci-docker-repro --json`。输出放到忽略的 artifacts 下。不要重定向到检出根目录的新文件。

## Phase 8.1 复建契约

在同一平台、同一提交和同组输入内比较。构建前按 Git 提交时间和统一权限整理输入，生成的来源记录与交付覆盖文件也执行同样的处理。设置 `SOURCE_DATE_EPOCH`，通过 Docker 导出器的 `rewrite-timestamp=true` 处理新层时间戳，输出仍保留在本地引擎。参见 [BuildKit 可复现构建说明](https://github.com/moby/buildkit/blob/master/docs/build-repro.md)。仅对单平台本地加载的构建设置 `--provenance=false`，避免内嵌证明改变索引 ID。Git 来源、构建记录和独立 CI 制品仍需核验。此设置不适用于将来对外发布的供应链证明。不同提交会改变 revision 标签，不能直接比较镜像 ID。

## 运行边界

|环境|支持范围|限制|
|---|---|---|
|Ubuntu 24.04 托管 Runner|默认本地 socket 和 docker driver，linux/amd64|三目标串行，两轮共用引擎，不复用别的 job 的状态|
|Mac ARM64|desktop-linux、Desktop 用户 socket，linux/arm64|原有 current 与历史工具继续由 Desktop 管理|
|没有 Engine|Python CI 与离线测试|不能作为镜像验收|

4 GiB 工作盘和 2 GiB 引擎内存是最低预检值。它们为依赖和 1 GiB 探针留出空间，不能保证 Desktop 虚拟磁盘或并发构建一定够用。一般命令 30 秒，索引与探针各 90 秒，每个构建最多 900 秒，整体 Docker job 40 分钟优先到期，最终 gate 3 分钟。工具版本、首个失败、构建和探针时长见摘要及定向记录。只读 checkout，禁用持久化认证，最终作业无仓库权限。对已有 main 的保护强度需另查仓库配置。

## 失败与复验

先定位最早失败的步骤。上游失败时不启动 Docker。单个目标失败会终止本轮，保留后续未运行状态。记录缺失、旧尝试、取消、跳过、超时、整体运行未完成均不能合并。重跑请选择整个工作流。若取消使清理无法完成，先按精确标签、归属和 ID 复核，禁止全局清理。

[镜像契约](docker-image-verification.md) · [本次证据](phase-4.3-report.md) · [排障索引](ci-troubleshooting.md)

## 4.5 行为

托管受限域允许从本地 OCI 目录导入 native 依赖层。两轮三目标仍全部执行。 见[作业图与复验](ci-artifacts-and-evidence.md)和[缓存策略](ci-cache-strategy.md)。

## 4.6 候选对象

原两轮构建的对象继续按约定回收。交付另行构建带版本标签的 A、B 各三份，校验内容后冻结摘要，按原 ID 再次导出并验证分发字节。详见[身份链](automated-delivery.md)。
