# 从代码变更到可复现实验

Git 在本地保存文件快照和父子关系，GitHub 托管远程仓库、PR、评审和 Actions。项目用提交固定实验版本，用 PR 保留变更动机和检查记录。

```mermaid
flowchart LR
    A[更新 main] --> B[短期功能分支]
    B --> C[工作区检查] --> D[暂存选定文件]
    D --> E[提交并推送] --> F[PR 对比 main]
    F --> G[评审与 Actions]
    G -->|需修改| C
    G -->|检查通过且允许合并| H[合并到 main]
    H --> I[核对远端与主线 CI] --> J[快进本地并验收]
```

## 从一次修改看 Git

Working Tree 是磁盘上的当前文件，Staging Area 是下次提交的候选快照。先看 `git diff`，按路径暂存后再看 `git diff --cached`。Commit 记录根目录树、父提交、作者与说明。Branch 是可移动的提交引用。Remote 为远程地址命名，`origin/main` 只代表上次同步得到的视图。推送前核实 owner 和源、目标分支，避免同步到其他账号。

Pull Request 描述从 head 向 base 引入的变化。Code Review 需对照业务边界、错误路径、测试、隐私、依赖和文档。新增提交或调整 base 后重查差异与检查结果。现有 [Actions](../.github/workflows/ci.yml) 在 PR、main 推送或手动触发时验证锁定安装、默认依赖、app 与 tests 的 Ruff 和编译、默认 pytest。增强、回环和正式实验另行验证。构建交付待 Phase 4。

## 为什么这次逐个合并

早期各阶段依赖前一阶段尚未合并的代码。堆叠 PR 便于只看局部增量，却使 main 长期停在初始网关。#1 进入主线后将 #2 的 base 从 feat/input-security 改为 main，以相同方式推进到 #6。每次核对新主线和原始头提交。后续从已同步的 main 创建短期分支，一次聚焦一个可验收目标。确有依赖时才短暂堆叠，前置合并后立即更新比较基线。

Git DAG 是由提交和父引用组成的有向无环图。下面箭头按开发时间绘制。[完整图](git-integration-plan.md)记录每次双亲合并。

```mermaid
flowchart LR
    A[67816bb] --> B[24583cb CI] --> M[5ee073c]
    A --> C[c2836a4] --> M
    C --> D[4fc2eaf] --> N[97d56e6]
    M --> N
```

|方式|结果与适用条件|
|---|---|
|Merge Commit|新提交连接两条历史。这里既保留 CI 又保留实验的原始提交|
|Fast-forward|本地落后且为祖先时只向前移动引用。用 `git merge --ff-only origin/main` 同步干净的 main|
|Squash Merge|将分支的净变化合成新提交，原有各提交不会因此成为主线祖先|
|Rebase|在另一基线上重放变化，通常产生新 SHA。共享与实验冻结历史保持原样|

## 如何核验和恢复

```bash
git fetch --no-tags origin main
git status --short --branch
git rev-list --left-right --count main...origin/main
git ls-remote --heads origin refs/heads/main
git rev-parse main origin/main
git merge-base --is-ancestor 2f10bf7 main
git show -s --format='%H %T %P' c637d18
git diff --name-status b395a33 c637d18
```

两侧计数均为零、实时远端 SHA 相符且本地无修改，才可报告同步。Commit SHA 识别整条提交记录，Tree SHA 识别目录快照。父提交不同的记录可能共享文件树。#6 的合并树相对原始头多出 CI 文件，不能宣称树完全一致。

每轮实验固定干净提交、锁文件、配置、数据摘要、运行环境与独立目录。保留[历史结果](../experiments/phase-2.6/)及[本次对照](../experiments/phase-2.7/)，分别追溯代码、运行身份和稳定结果。出现偏差先保留工作区、分支、日志摘要和父提交，暂停后续合并。通过新分支修正并复验。需要撤销合并时，核实主线父提交和依赖顺序后按授权创建反向变更 PR，保留原始图，禁止强推。
