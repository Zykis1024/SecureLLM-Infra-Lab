# CI 报告的生产、下载与验收

[CI](../.github/workflows/ci.yml) 由 pull_request、main 推送和手动事件驱动。单独手动执行 [Python 流程](../.github/workflows/platform-compatibility.yml) 仅跑 Python。主流程七个作业，权限 contents: read。Actions 固定完整提交，包括 cache 6.1.0、upload-artifact 7.0.2、download-artifact 8.0.2，升级时重验 Node 与 Runner 兼容、输出字段和 ZIP 格式。

```mermaid
flowchart TD
 F[fast] --> D[default]
 F --> E[enhanced]
 F --> P[Python Quality Gate]
 D --> P
 E --> P
 P --> B[Docker Build CI]
 B --> V[Evidence Verification]
 P --> G[CI Quality Gate]
 B --> G
 V --> G
```

## 一次尝试只移交一个报告包

```mermaid
flowchart LR
 A[Python 三角色回执] --> C[规范字段与语义]
 B[构建运行及清理] --> C
 C --> D[六份 JSON 与 summary.md]
 D --> M[manifest.json]
 M --> U[上传八个文件]
 U --> R[ID 名称 归档摘要]
```

`sl45-v1-运行号-尝试号` 按 PR、push、手动分别请求保存 3、7、1 天。API 返回的 expires_at 才是实际到期时间。明确目录、禁止覆盖、禁隐藏文件，缺文件失败。manifest v1 的 role=execution，identity 含项目名和数字 ID、工作流、事件、run、attempt、checkout、tree，PR 加 number、head、base。files 记录其余七件的字节数和 SHA-256。上游输出提供清单摘要，上传步骤提供传输摘要与 ID。包中不预写未来状态。缓存保存与最终放行查后续步骤。

|文件|关键约束|
|---|---|
|python.json|三角色计划、完整收集、默认集摘要、增强增量、SDK 事件及两模式复现|
|cache.json|域、键、恢复、用量、消费和构建器回收，不宣称未来保存成功|
|images.json|平台、基础镜像、来源、配置、两轮三目标和实际镜像 ID|
|integration.json|native、hybrid、dual，回环与内部客户端、审计和生命周期|
|evaluation.json|离线卷持久化、两轮配对、独立读取和清理|
|timings.json|集成总毫秒，阶段耗时在对应报告，平台动作查看作业时间线|
|summary.md|基于数据重建的展示，不能替代校验|

## 独立读取

```mermaid
flowchart TD
 A[上游 ID] --> B[新 Runner 下载 ZIP]
 B --> C[归档摘要及成员约束]
 D[外部清单摘要] --> E[清单与文件重算]
 C --> E
 E --> F[身份与业务复验]
 F --> G[独立回执]
```

下载端按一个 ID 关闭自动展开，摘要不符失败。只从可信检出执行 [验证器](../scripts/ops/evidence.py) 和历史 [4.4 契约](../experiments/phase-4.4/verify.py)。只读解析直接成员，拒绝重复、路径、链接、额外文件和超限内容。ZIP 上限 6 MiB，逻辑合计 5 MiB，单件 2 MiB。验证 JSON 类型、集合、规范编码和重算摘要。保留旧契约是明确依赖，升级需同步审查字段与夹具。校验无签名，不防生产者和验收逻辑同时失信。

在可信检出使用 Python 3.12。先设置 ID、MANIFEST、ARCHIVE，分别取自相应 attempt 的上传输出和独立回执 VERIFIED_RECORD，摘要为 64 位小写十六进制，另从平台核对 digest 去掉 sha256 前缀。在新目录下载，避免覆盖。

```bash
set -e
test -n "$ID" && test -n "$MANIFEST" && test -n "$ARCHIVE"
work=$(mktemp -d)
bundle="$(cd "$work" && pwd -P)/report.zip"
gh api "repos/Zykis1024/SecureLLM-Infra-Lab/actions/artifacts/$ID/zip" > "$bundle"
.venv/bin/python -I -B scripts/ops/evidence.py --bundle "$bundle" \
  --expected-manifest-sha256 "$MANIFEST" --archive-sha256 "$ARCHIVE"
EVIDENCE_BUNDLE="$bundle" EVIDENCE_SHA256="$MANIFEST" make ci-evidence-verify
```

最后两条可断网执行。Make 入口验证清单和内容，完整传输核验请使用上一条。校验后对比回执的 run、attempt、仓库、checkout 和 tree 与目标事件，独立离线命令无法推断你打算核验的提交。重打包仅用于复验，要求文件顶层只有 identity、documents，documents 按六份 JSON 去后缀命名。`EVIDENCE_INPUT="$input" EVIDENCE_OUTPUT="$fresh" make ci-evidence-pack` 要求指定全新目录，生成同一清单不等于新的平台回执。过期后仅可复核保留的[跨运行摘要](../experiments/phase-4.5/README.md)，需要完整报告时重新运行全部作业。

## 门与身份

```mermaid
flowchart LR
 A[上游失败 取消 跳过] --> B[always 汇总]
 C[身份或摘要不符] --> B
 B --> X[拒绝放行]
 D[三份成功回执一致] --> G[通过工作流门]
```

检查同次 Python 记录摘要、配置、镜像映射、运行摘要、上传标识与双摘要。工作流被整体取消也不能合并。分支保护独立管理。缓存失效见[策略](ci-cache-strategy.md)。

```mermaid
flowchart LR
 A[工具头] --> B[测试合并树 A]
 B --> C[相同树完整重跑 B]
 C --> D[提交脱敏实验和文档]
 D --> E[最终 PR 测试合并]
 E --> F[正式合并 核对父树]
 F --> G[push main 新回执]
```

正式主线的 SHA 与制品写回 [PR](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pull/20)，避免自指提交。参考 [GitHub 制品](https://docs.github.com/en/actions/how-tos/writing-workflows/choosing-what-your-workflow-does/storing-and-sharing-data-from-a-workflow)。

## 4.6 第二份制品

原八文件保持不变。新增 sl46-rehearsal-版本-run-attempt，含单个 delivery.json。两者均按 PR 3 天、push 7 天、手动 1 天申请。检查 DELIVERY_RECORD 回执与平台 ID、归属、大小、到期和 ZIP 摘要。独立作业只读取数据，验证程序来自可信检出。SHA-256 不能代替签发者身份。

本机已生成的单文件可执行 `DELIVERY_FILE="$file" DELIVERY_SHA256="$expected" make delivery-verify`，两个值取本次成功输出。对下载的 ZIP，在可信项目根执行以下命令，参数依次是显式文件、独立文件摘要和平台归档摘要，均需来自目标运行。不要将包内脚本作为核验工具。

```bash
.venv/bin/python -B -c 'import sys,pathlib; from scripts.ops.delivery_record import verify; print(verify(pathlib.Path(sys.argv[1]),*sys.argv[2:]))' "$zip" "$expected" "$archive"
```

对照返回的 source、evidence、version 与 4.5 回执及本次检出。超过保留期只能核验归档观测，重新取得交付资格须完整重跑。
