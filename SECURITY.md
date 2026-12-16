# 安全维护说明

[公开前隐私审查](docs/release/privacy.md) · [发布审批清单](docs/release/README.md)

本项目目前用于本地工程实验。维护范围包括 main 的默认 Mock、两种检查模式、合成评测和可选 [DeepSeek 后端](docs/deepseek.md)。旧分支供历史复核，不承诺独立补丁周期。尚无生产支持、响应时限或奖励计划。

## 使用边界

- 仅在回环地址运行服务。Mock 可能回显消息。调用 DeepSeek 会把审核后的上下文交给外部供应商，产生按量费用。仅使用允许外发的合成数据。客户端使用临时网关令牌，上游密钥只放在本机私有目录。
- 不提交 .env、身份注册表、真实凭据、摘要、用户消息、原始 HTTP 日志或未经审查的截图。样本仅用经核验的合成字段。
- 不要在公共 Issue、PR 或讨论中粘贴隐私信息、完整认证头或个人配置。

## 反馈

请通过 GitHub 的 [Report a vulnerability](https://github.com/Zykis1024/SecureLLM-Infra-Lab/security/advisories/new) 私下提交。如入口不可用，请仅请求私下联系方式，暂缓提供事件细节。只附受影响版本、组件和脱敏后的现象。请勿发送凭据、真实用户数据、完整日志或私人配置。

**Private reporting.** Use GitHub’s [private reporting form](https://github.com/Zykis1024/SecureLLM-Infra-Lab/security/advisories/new). If unavailable, request a private contact without disclosing details. Include the revision, affected component and sanitized impact. Do not open a public issue or PR containing sensitive information.

[工程安全边界](docs/security.md)说明具体控制与局限。[认证说明](docs/authentication.md)和[审计说明](docs/audit-logging.md)分别介绍本地配置及允许记录的元数据。

## 本地运维信息

使用 make logs 仅分享事件计数。提交问题前检查本地上下文、路径和敏感字段，不上传原始 Docker 输出、环境变量或 artifacts。手动项目状态无法核验时请保留现场，参见[清理边界](docs/resource-cleanup.md)。

## 镜像构建边界

工作流只读取仓库，使用固定索引、独立暂存、无凭据持久化的检出和仅本地加载。探针不得联网、挂载宿主或导入个人凭据。审阅 PR 时同时检查工作流、构建文件、验证逻辑及输出字段。回执依赖工作流本身的可信度，无法提供独立签名证明。

## CI 临时资源

容器验收只用合成请求。不要分享完整环境、临时身份、Compose 展开或未经筛选的日志。按项目双标签和镜像 ID 核对资源，遇到归属冲突立即停止相关清理。仅保留[受控运行观测](docs/container-integration-contracts.md)。

## CI 缓存和报告

私库中的缓存内容也按可能被分支读取处理。禁止放入凭据、用户消息、环境目录或业务运行镜像。仅从可信检出验证下载包，不在解压目录执行脚本。记录 ID、摘要和稳定运行页，禁止保留临时下载地址。错配时停止使用该包并检查来源，按[流程](docs/ci-troubleshooting.md)恢复。

## 发布与恢复

仅允许本机动态回环端口和合成卷。交付报告仅保留经筛选的来源、镜像摘要和行为观测。禁止上传镜像归档、登录配置、签名下载地址及真实审批凭据。仓库私有性无法代替包可见性核验。审批被撤回、来源变化、部分写入或恢复失败时停止激活，保留最后一次有效集合，按[审批边界](docs/release-approval.md)和[恢复步骤](docs/rollback-runbook.md)调查。

## 构建证据

仅用可信检出中的验证器处理独立下载的报告。对照仓库、运行、尝试、制品 ID 和外部摘要。记录冲突或来源缺失时停止放行，避免公开原始日志和临时下载地址。[复核方法](docs/ci-cd-acceptance.md)
