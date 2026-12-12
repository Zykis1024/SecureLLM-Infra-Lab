# 六个依赖 PR 的集成记录

2026-12-12 · Zykis1024/SecureLLM-Infra-Lab · [完整 SHA、文件树和回归依据](../experiments/phase-2.7/integration-manifest.json)

## 合并前

本地 main 为 67816bb。远程 main 新增了仓库所有者确认保留的 24583cb，仅加入 [.github/workflows/ci.yml](../.github/workflows/ci.yml)。六个功能分支本地与远端、对应 PR 头一致，逐段验证祖先关系。工作区无修改。GitHub 网页确认身份 Zykis1024 和私有仓库。允许 Merge Commit，未见经典保护条目或规则集。按授权暂时关闭自动删除头分支，合并完 #6 后已恢复。

```mermaid
flowchart LR
    A[67816bb] --> B[24583cb CI]
    A --> P1[c2836a4 输入] --> P2[4fc2eaf 输出] --> P3[e506187 审计]
    P3 --> P4[afdb94e 认证] --> P5[24b7964 NeMo] --> P6[b395a33 评测]
    B --> M1[5ee073c] --> M2[97d56e6] --> M3[3b014c7]
    M3 --> M4[30aec6d] --> M5[7ba2d71] --> M6[c637d18]
    P1 --> M1
    P2 --> M2
    P3 --> M3
    P4 --> M4
    P5 --> M5
    P6 --> M6
```

## 审查与执行

六个 PR 的作者及来源均为 Zykis1024 在本仓库的分支。初审均开放、非草稿、无冲突，未显示待解决的阻塞性审查。AI-assisted review 核对功能范围、测试、配置和提交图。没有代替他人提交审批。六项 PR 合并前各显示 0 项检查。下表链接为合并后 main 推送触发的独立检查。

|PR 与内容|来源 feat/ 后缀|原目标|提交数|文件数|新增 / 删除|合入 main|CI|
|---|---|---|---:|---:|---|---|---|
|[#1 输入检查](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/1)|input-security|main|2|12|+519 / −11|5ee073c|[通过](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/48941419202)|
|[#2 输出检查](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/2)|output-security|feat/input-security|3|15|+512 / −25|97d56e6|[通过](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/48941555336)|
|[#3 策略审计](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/3)|policy-audit|feat/output-security|4|28|+1606 / −49|3b014c7|[通过](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/48941623406)|
|[#4 身份与限流](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/4)|auth-rate-limit|feat/policy-audit|4|32|+2008 / −316|30aec6d|[通过](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/48941682429)|
|[#5 NeMo](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/5)|nemo-guardrails|feat/auth-rate-limit|5|30|+2495 / −48|7ba2d71|[通过](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/48941746130)|
|[#6 评测](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/6)|security-evaluation|feat/nemo-guardrails|8|70|+8798 / −9|c637d18|[通过](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/48941808422)|

前置提交进入 main 后，逐个将 #2 到 #6 的基础分支改为 main。GitHub 提示旧评论可能过时，因此每次重新核对变更数、头提交、评审、检查、合并能力和目标。用 GitHub 网页创建双亲合并提交，随后从远程获取 main。每次均验证第一父提交为前一次 main，第二父提交为原始 Head，且相对 Head 只增加原样保留的 CI 文件。每次检查远程分支仍在原 SHA。未直接推送 main。

## 可重复的图核验

```bash
git log --graph --decorate --oneline --all
git rev-list --parents -n 1 c637d18
git merge-base --is-ancestor b395a33 c637d18
git diff --name-status b395a33 c637d18
git diff --exit-code 24583cb c637d18 -- .github/workflows/ci.yml
git diff --shortstat 24583cb c637d18
```

合入的增量为 121 个文件，+15613 / −133。文件总数按起点与终点比较，同一文件可能出现在多个 PR。若后续出现偏差，保留当前提交和证据，在新分支提出修正。确需回退时先核对父提交和后续依赖，从最近的合并逆序评估，按授权创建 revert PR，重新验收。禁止直接重写共享主分支。
