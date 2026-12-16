# 原库维护手册 · Maintainer runbook

[发布清单](README.md) · [隐私边界](privacy.md) · [贡献流程](../../CONTRIBUTING.md) · [交付批准](../release-approval.md)

## 仓库展示

- About 候选文案：A reproducible LLM gateway lab with guardrails, cost controls, Kubernetes, CI/CD, observability and optional DeepSeek inference.
- Topics 建议选用 `llm`, `llm-security`, `ai-infrastructure`, `llm-gateway`, `guardrails`, `deepseek`, `fastapi`, `docker`, `kubernetes`, `helm`, `github-actions`, `prometheus`, `grafana`, `observability`, `devsecops`。
- [分享图片](../media/social-preview.png)尺寸为 1280 × 640。上传后在桌面和小屏核对裁切。公开前不使用外部徽章服务。已有双语导航指向本地许可文件。
- [演示入口](../demo/README.md)提供无密钥场景。集群、监控和 CI 展示只用经过审阅的报告，避免直接录制私人桌面。

## 私有准备期和公开后的差异

| 控制 | 私有准备期 | 经授权公开时 |
| --- | --- | --- |
| 主线 | 在 PR 里验证修改，核对当前提交和全部检查 | 按可用功能为 main 启用规则集，要求 PR、最新提交通过 CI Quality Gate，禁止强推和删除。检查名称以合并界面为准。单维护者不设置无法满足的自审条件。 |
| 贡献 | CODEOWNERS 负责评审分配，权限另行核实 | 用外部贡献者视角测试表单、只读权限及 Fork PR。外部使用 pull_request，不执行带写权限的外部提交。 |
| 运行 | 只读 contents，托管 runner，合成数据，不传入供应商密钥 | 复核 Actions 外部贡献批准策略和缓存范围，使用干净环境复跑，并检查证据归属。 |
| 反馈 | 既有私下渠道，不假定用户有公开邮箱 | 启用并确认 GitHub 私密反馈入口可用，随后更新 SECURITY.md。无法启用时先落实备用渠道。 |
| 更新 | 人工审查锁文件与固定 Action 提交 | 每月复核 Python、Actions 和镜像版本。可按维护能力启用 [Dependabot 候选配置](dependabot.yml.example)，先演练单个更新，避免自动创建大量 PR。 |
| 发行 | 无公开包或发布令牌 | 重新核验许可证、主线、清单和来源。无单独授权不打标签、不发 Release、不推镜像。 |

外部 PR 不应使用项目付费资源。保持当前只读工作流、固定版本和缓存范围。若新仓库、改名或迁移，需同步审查证据绑定，不能只替换可见性。原始私库截图、制品和缓存不作为演示下载包。

## 违规或失败处理

新材料未经审查、发布对象与批准范围不一致、证据无法验证时停止公开。保留私有原件和失败记录。由维护者决定延期、等待制品过期或改用隔离快照。若已公开发现私人材料，先限制传播并联系维护者。恢复私有无法收回已复制内容。不得移动历史标签或自动清除开发分支。

[GitHub 可见性说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility) · [私密反馈配置](https://docs.github.com/en/code-security/security-advisories/working-with-repository-security-advisories/configuring-private-vulnerability-reporting-for-a-repository)
