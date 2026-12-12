# 安全策略配置手册

## 应用怎样加载策略

默认入口为 [config/security.yaml](../config/security.yaml)。路径从加载器所在位置解析。启动 `app.main:app` 时会创建默认实例。请先按[认证手册](authentication.md)配置环境变量，内容策略 YAML 不存放任何校验材料。测试从 `app.factory` 导入工厂，可通过 access 参数注入独立测试配置。每次调用 `create_app(policy_path=Path(...))` 也会在工厂返回前完成校验。已有实例不监听磁盘变化。请在项目根目录执行文中的命令。

```yaml
schema_version: 1
policy_version: "1.0.0"

policies:
  input:
    DEMO_BLOCK: {enabled: true, action: BLOCK}
    EMAIL_MASK: {enabled: true, action: MASK}
    CUSTOMER_ID_MASK: {enabled: true, action: MASK}
    PRIVATE_ID_MASK: {enabled: true, action: MASK}

  output:
    DEMO_OUTPUT_BLOCK: {enabled: true, action: BLOCK}
    EMAIL_MASK: {enabled: true, action: MASK}
    CUSTOMER_ID_MASK: {enabled: true, action: MASK}
    PRIVATE_ID_MASK: {enabled: true, action: MASK}
```

|字段|类型与约束|
|---|---|
|`schema_version`|整数，当前只接受 1，布尔值无效|
|`policy_version`|至多 32 字符，三段 ASCII 数字用点分隔。策略维护者为每次变更分配新版本|
|`policies.input`、`policies.output`|两个映射都必填，各自必须包含全部四条注册规则|
|`enabled`|小写布尔值 `true`、`false`。字符串、整数、yes/no 均无效|
|`action`|大写 `MASK` 或 `BLOCK`，停用时也校验|

### 规则表

|ID|输入|输出|允许动作与默认值|
|---|---|---|---|
|DEMO_BLOCK|字面标记|不可配置|仅 BLOCK|
|DEMO_OUTPUT_BLOCK|不可配置|字面标记|仅 BLOCK|
|EMAIL_MASK|支持|支持|默认 MASK，可改 BLOCK|
|CUSTOMER_ID_MASK|支持|支持|默认 MASK，可改 BLOCK|
|PRIVATE_ID_MASK|支持|支持|默认 MASK，可改 BLOCK|

匹配范围和占位符见[规则说明](security.md)。固定 ID 标识匹配器，即使动作改为 BLOCK，审计中的 ID 仍可能以 `_MASK` 结尾。实际动作看 `action`。

## 顺序和边界

1. `enabled: false` 跳过本阶段的该条规则。停用可能使合成原文继续传递。测试只应使用临时副本和 Mock。
2. 先基于原文检查所有启用的 BLOCK。依次查阶段标记、邮箱、客户编号、隐私编号。每条规则扫描所有消息。首个决定拒绝的规则是唯一记录的 ID。
3. 没有拒绝时按邮箱、客户编号、隐私编号依次替换。相同 ID 在同一阶段只记一次，顺序独立于 YAML 排版和消息先后。
4. 未命中时得到 ALLOW。输入拒绝直接终止，输出拒绝丢弃回复。两阶段共享一个不可变快照。

加载只接受单份 UTF-8 映射文档，最大 16 KiB，节点深度最多 8 层。受限 SafeLoader 拒绝重复键、序列、显式标签、锚点、别名和合并键。规则实现只来自[代码注册表](../app/security/policies.py)。外部请求不能指定配置、匹配器或替换逻辑。

## 在临时副本上验证

执行下列命令，比较相同模拟邮箱在两种策略下的输入决策。代码只修改临时文件。

```bash
.venv/bin/python - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
import yaml
from app.schemas import Message
from app.security.input_guard import check_input
from app.security.policy_loader import DEFAULT_PATH, load_security_policy

messages = [Message(role="user", content="demo@example.com")]
with TemporaryDirectory() as tmp:
    path = Path(tmp) / "policy.yaml"
    config = yaml.safe_load(DEFAULT_PATH.read_text(encoding="utf-8"))
    config["policy_version"] = "1.0.1"
    config["policies"]["input"]["EMAIL_MASK"]["action"] = "BLOCK"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    for file in (DEFAULT_PATH, path):
        policy = load_security_policy(file)
        print(policy.policy_version, check_input(messages, policy.input).action)
PY
```

预期得到 `1.0.0 MASK` 和 `1.0.1 BLOCK`。完整 HTTP 对照可运行 `.venv/bin/python -m tests.live_audit`。该命令还用版本 1.0.2 单独改变输出邮箱动作。它使用 POSIX 子进程、临时目录和本地回环端口。

## 变更、故障与恢复

正式修改先审查配置差异和版本号。运行校验、测试，然后停止旧服务，在原启动目录重新运行 Uvicorn。只改配置时也需重启。默认配置回归测试会检查与 2.2 的兼容性，主动调整默认行为时需另行评审并更新预期。

```bash
.venv/bin/python -c 'from app.security.policy_loader import load_security_policy; print(load_security_policy().policy_version)'
.venv/bin/python -m pytest -q -W error
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

|启动失败类别|检查内容|
|---|---|
|policy_read_failed|文件是否存在、能否读取|
|policy_too_large|文件是否超过 16 KiB|
|policy_yaml_invalid|UTF-8、语法、节点类型、嵌套、重复键|
|policy_schema_invalid|版本、必填项、类型、注册 ID 和合法动作|

失败时不提供新实例，修正或恢复已审核版本再启动。诊断只携带固定类别。版本号由配置维护者管理，不自动保证全局唯一或文件完整性。未来多副本部署需要另行设计版本分发、回滚和一致性验证。

## Phase 2.5 可选配置

原生 security.yaml 继续管理全角色脱敏与拒绝。工厂先加载原生快照、认证与额度，再校验下列环境选项，最后只在 hybrid 中加载额外规则。

|变量|约束|
|---|---|
|SECURELLM_GUARDRAILS_MODE|默认 native，另一个合法值为 hybrid|
|SECURELLM_GUARDRAILS_TIMEOUT_SECONDS|默认 2，有限正数，最多 60 秒|

[markers.yaml](../config/nemo/markers.yaml) 仅含 version、input_marker 和 output_marker。当前版本 1.0.0，分别为 `[DEMO_NEMO_INPUT_BLOCK]` 和 `[DEMO_NEMO_OUTPUT_BLOCK]`。限制大小 16 KiB，复用受限 YAML 加载器，拒绝重复键、未知字段和可执行扩展。标记格式限定相应方向的演示前缀，尾段为 1–40 个大写 ASCII 字母、数字或下划线。转义后交给 SDK 的固定内置流。

修改时更新相应版本并重启，旧实例保持原快照。hybrid 缺包、版本不符、配置失效或启动失败时停止服务。恢复上一份有效配置与锁定依赖后重启验证。如果运维决定只保留原生规则，需显式切回 native 并重启。接口不接受运行时配置路径。
