# DeepSeek 接入与运行手册

本文介绍默认 SQLite 账本。启用 [Redis 共享配额](distributed-quota.md) 时，云端请求还需要 Idempotency-Key，账本、恢复方式和重试规则也随之改变。

## 本机使用

默认后端是 Mock。选择云端时无需安装模型或 GPU。通过检查的对话上下文会离开本机。只使用允许外发的合成内容，规则脱敏可能存在遗漏。不要在消息中放入账号、密钥或私人材料。

1. 按项目开发环境说明同步锁定依赖。首次使用在本机终端执行 `make deepseek-key`，按隐藏提示输入一次。已有密钥不必重复安装。程序在用户主目录下的 `.config/securellm-lab/` 创建私有文件，拒绝覆盖。
2. 在仓库根目录执行 `make deepseek-serve`。进程监听 `127.0.0.1:8017`，启用指标和本机 Flash 后端。启动不付费。Ctrl+C 停止，临时 `gateway.key` 随之删除。异常断电若留下该文件，请先确认没有其他服务使用，再移走旧的临时令牌文件。保留 `deepseek.key` 和 `deepseek.sqlite`。
3. 在第二个终端进入同一仓库。以下例子默认使用 Mock，只验证本机访问。若需要一次**按量付费**问答，将 `mock` 改成 `deepseek-flash` 后执行。客户端只读取网关令牌，切勿把 DeepSeek 密钥当网关令牌。

```bash
.venv/bin/python - <<'PY'
from pathlib import Path
import httpx
key = (Path.home() / ".config/securellm-lab/gateway.key").read_text()
with httpx.Client(trust_env=False, timeout=55) as client:
    response = client.post(
        "http://127.0.0.1:8017/v1/chat/completions",
        headers={"Authorization": "Bearer " + key},
        json={"model": "mock", "messages": [{"role": "user", "content": "Say hello."}]},
    )
    print(response.status_code, response.json())
PY
```

`make deepseek-live` 是独立的**计费命令**，每次最多发出两次固定英文 Flash 请求，禁用连接重试。它不在 CI、回归或启动流程中。只有明确需要再次付费验收时才运行。

## 模型路径

```mermaid
flowchart TD
    A[客户端] --> B[认证及限流]
    B --> C[模型许可和输入检查]
    C -->|mock| D[Mock]
    C -->|显式匹配| E[并发和熔断检查]
    E --> F[SQLite 预算预留]
    F --> G[DeepSeek 或隔离模拟上游]
    G --> H[解析完整结果及用量并结算]
    D --> I[输出检查]
    H --> I
    I --> J[JSON 或重新分帧的 SSE]
    H --> K[聚合指标]
```

`app.main:app` 读取以下配置，仍需按原网关要求配置 `SECURELLM_API_KEY_DIGESTS`。本机便捷命令单独创建临时客户端身份并固定使用 Flash。

|变量|用途|
|---|---|
|`SECURELLM_PROVIDER`|缺省 `mock`。`fixture` 只连接实验网络的 probe 服务。`deepseek` 只连接固定 HTTPS API，CI 环境拒绝云端模式|
|`DEEPSEEK_API_KEY_FILE`|上游密钥文件的绝对路径。使用专用目录及最小权限，禁止提交|
|`SECURELLM_BUDGET_DB`|本机可写的绝对 SQLite 路径。与密钥分开，重启保留|
|`SECURELLM_DEEPSEEK_MODEL`|缺省 `deepseek-flash`。可单独配置 `deepseek-v4-pro`，需要重新核对费率，尚未实付验证|
|`SECURELLM_METRICS`|设为 `1` 启用 `/metrics`，仅供可信网络采集|

调用者只能选择 Mock 或后端已配置的单个模型。禁止通过请求指定上游地址。使用 [DeepSeek Chat Completions](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion/)，关闭思考模式。仅支持文本、单选项。请求序列化上限 16 KiB，输出上限 512 Token，累计响应上限 256 KiB，文本上限 32 KiB。模型别名可能随平台升级而变化。

### 流式语义

云端请求设置 `stream: true` 后，网关接收 SSE 并记录首段非空正文到达时间。收到有效终止、用量和 `[DONE]` 后先结算，再审核整段回答。授权输出按 32 个字符分段，结束帧含 usage，最后发送 `[DONE]`。跨片段的拦截和脱敏对整段文本生效。客户端会等待生成和审核完成，无法边生成边显示。缺帧、超限或解析失败时不返回已有片段。

## 费用与故障

按 [2026-12-15 官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 采用高峰估值。每百万 Token 的缓存命中输入、未命中输入、输出分别为 Flash 的 0.04、2、8 元及 Pro 的 0.30、9、27 元。用量来自上游。每次变价请同时更新 `app/budget.py`、单元测试和版本化实验口径。

- SQLite 以十亿分之一元记录金额。北京时间按请求发起日计入每日 1 元和当前账本累计 10 元的估算预算。写事务内按请求字节数加 2048 的输入余量及最大输出预留，成功后按实际 Token 估算结算。输出被拦截仍会消耗模型费用。
- 网络结果不明、格式异常或进程中断时保留预留。明确拒绝或连接未建立时释放。通过本地账本核对未结算记录与平台账单，避免反复重发或删除账本。预留是估计，不能保证平台实扣上限。各独立数据库、其他客户端、其他设备不共享预算。
- 每个服务进程最多两个并发，连续三次失败后暂停约 30 秒，冷却后允许一次探测。普通服务仅在建立连接失败时额外尝试一次，总上游时限 45 秒。禁止对已发送的付费请求盲目重试。
- 401 检查网关令牌，403 检查策略结果，422 检查模型或大小，429 检查网关限流。503 按错误码区分预算、熔断、上游身份、余额或限速，504 表示超时。没有自动切换到更贵模型的路径。
- 需要停用时退出本机服务，原服务保持 Mock，或恢复 `SECURELLM_PROVIDER=mock` 并重启。凭据轮换与计费争议在供应商控制台处理。

## 复核

`make test-deepseek` 离线运行。准备与 Phase 5、6 相同的 Docker、kind、kubectl、镜像及本地依赖后，在干净提交执行 `make deepseek-verify`。构建可能访问镜像源。实验使用无凭据模拟服务，分别运行 Compose 与临时 kind，结束清理本轮资源。验收数据位于 `artifacts/phase-7/offline-*.json`。

[面板定义](../deploy/deepseek/dashboard.json) 在临时 Compose 中验证。指标前缀 `securellm_llm_`，区分模拟和云端。上游成功计数包含随后被输出策略拦截的请求。预算按账本统计，进程计数在重启时归零。实验的临时数据库不承担真实扣费控制。未将密钥挂载到集群，也未将已运行的开发环境切换到云端。
