# 软件版本与受控变更

`make version-check` 以 pyproject.toml 的 project.version 为输入，读 uv.lock 中唯一的同名 virtual 根和 app/factory.py 中唯一的 FastAPI 常量。项目未作为普通发行包安装，网关运行镜像也不携带 pyproject，故应用保存受校验的投影。镜像内探针解析打包后的文件，两个网关还实际查询 OpenAPI。健康端点和 /v1 路由保持不变。

```mermaid
flowchart LR
 P[pyproject.toml] --> V[versions.check]
 L[uv.lock 根包] --> V
 F[FastAPI 声明] --> V
 V --> S[SemVer 与 OCI version 标签]
 V --> G[拟议 Git 标签]
 F --> H[网关 OpenAPI]
 F --> E[评测镜像内文件]
```

## 格式与边界

三段十进制整数各 0 到 99999999，禁止多余前导零。只支持稳定版和正整数 rc，按数字元组排序，同一三段下稳定版高于所有 rc。例如 Python 0.2.0rc1 对应 SemVer 0.2.0-rc.1，拟议引用 v0.2.0-rc.1。禁止 epoch、dev、post、本地后缀、构建元数据、隐式修正和空白。数据集 v1、策略标识、报告 schema 及 Mock 模型独立演进。

当前 0.1.0 未发布。实验 A 在隔离目录合成 0.1.0rc1，B 使用检出原值。A 记录源提交及不同的实际输入摘要，不能当作历史 Git 发布。若基础版本变为 rc1，现有前驱选择会安全停止，须先明确新的已验证前驱。

## 变更流程

在洁净检出执行 `NEXT_VERSION=0.1.1rc1 make release-plan`。只预览，不自动修改源文件。工具在临时目录运行 uv version --frozen --offline，精确投影唯一虚拟根包和运行常量，再运行 uv lock --check --offline。三文件各只许改一行。重读原文件排除并发漂移。使用 frozen 避免已安装 wheel 但无索引元数据时重新解析失败。

补丁候选只适用于兼容修正。若引入新功能可评估次版本候选。先审阅 CHANGELOG、标签和私有包冲突。无法确认包历史时停止正式分配。确定变更后用单独 PR 同步三文件，复核锁无其他变化，跑完整质量门。已有版本不得改指向。这里没有自动写版本、建标签或发布入口。

## 规范依据

参照 [Python 版本说明](https://packaging.python.org/en/latest/specifications/version-specifiers/)和 [SemVer 2.0.0](https://semver.org/)确定预发布顺序与表示。本项目只支持两者中可按上述规则互转的子集。uv 行为按仓库固定版本的命令帮助与隔离实测核对。
