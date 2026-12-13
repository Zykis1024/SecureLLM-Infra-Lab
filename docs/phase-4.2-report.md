# Phase 4.2 · 工具提交验收

2026-12-13，基线 `84b0902`，分支 `ci/python-quality-gates`。[PR #17](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/17) 上首个版本 `1221679` 加入分层检查，`819e2cc` 修正同秒编译缓存，`ecd4c8b` 归档实测数据。本文固定于可重验的工具版本。最终审查头、合并与主线独立运行见 PR 和主线回执。

## 实际运行

|环境|结果|
|---|---|
|Mac M5 ARM64，3.12.15|Fast 152，默认 734，增强 752，原 verify-python 通过|
|GitHub Ubuntu AMD64，3.12.16|同样三组用例与摘要，三个 job 和最终汇总通过|
|独立中文空格克隆|默认安装后 Fast 通过，再安装增强、重复同步和跑 Full；临时目录已回收|
|离线回归|平台 37、运维 67、Docker 140、Compose 93、NeMo 18、CI 48|
|新评测|每组 60，Native 55 次 Mock 调用、0 个 SDK 事件，Hybrid 50 次调用、100 个事件；与旧样本逐条一致|

增强集合包含默认和专项。新增 48 项 CI 测试使 686/704 变为 734/752。旧检查映射见[迁移清单](../experiments/phase-4.2/coverage-mapping.json)。新目标 6 个，保留已有 81 个。

[首次 PR](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49053228258) 作业合计 84 秒，窗口 66 秒。[修复后工具 PR](https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/49053487743) 实际检出 `89777335bc64609d6962473d9ea1cf4fe9e96914`，四作业 16/28/34/4 秒，合计 82 秒，观察窗口 62 秒。4.1 主线两作业合计 98 秒。事件和覆盖不同，样本有限，不据此推算提速或计费。可复查[作业与步骤](../experiments/phase-4.2/github-actions-validation.json)。

本机已有环境 Full 约 37.32 秒，新克隆约 42.24 秒。已有环境 Fast 五次中位约 2.88 秒。独立克隆默认安装约 1.82 秒，补齐增强约 3.78 秒，重复约 0.07 秒。宿主工具可复用，下载和缓存命中未独立测量。

## 故障与限制

首次本地计划测试遗漏 doctor-python 的允许项，补充精确名称后通过。独立夹具显示固定时间戳和文件大小时旧编译可错误返回零，加入 -f 与回归测试后返回非零。隔离克隆验证 lint、格式、语法、断言、警告、空集合和锁漂移共七项均拒绝，恢复后 Fast 通过。未制造远程故障。

GitHub 连接器返回 404，改用同身份的 CLI。主线分支接口显示未保护，上级规则查询返回 403，未更改保护或计费。正式实验保留必要的作业字段和摘要。详情见[档案](../experiments/phase-4.2/README.md)。

未修改镜像输入、Docker 管理或运行策略。CI 独立计划复用原 CLI，既有编译步骤改为强制重编。用原 Python 计划与容器离线测试复验。未在本轮重新启动 Desktop 或实跑镜像，旧 Current 绑定前一提交，下次容器使用前应按 [Current 工作流](docker-fresh-clone.md) 刷新。下一步见 [4.3 准备](docker-ci-readiness.md)。
