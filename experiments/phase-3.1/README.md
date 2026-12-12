# Phase 3.1 · ARM64 验收证据

2026-12-12。在提交 `364b12c` 对同一脚本独立执行两轮。第一轮从项目根启动，第二轮在仓库外调用绝对路径。参阅[验证方法](../../docs/docker-validation.md)和[报告](../../docs/phase-3.1-report.md)。

|文件|核验方法|
|---|---|
|[环境](environment-summary.json)|对照主机、CLI 与 Engine 平台。VMM 实现未单独确认，记为 null|
|[镜像](image-inventory.json)|按仓库摘要识别内容。标签会变化，镜像大小按 inspect 口径记录|
|[验证](docker-validation.json)|每轮按顺序记录 14 个检查、退出码与单调时钟耗时。统计来自测试 HTTP 容器|
|[兼容性](compatibility-matrix.md)|区分依赖安装、导入、命令执行和仅有候选文件|

本地原始结果按运行 ID 存在忽略目录 `artifacts/phase-3.1/securellm-p31-<id>/`。归档摘录检查行、受控统计字段和镜像身份，不含完整诊断。两个运行 ID、执行时间和资源读数允许不同。以下命令从仓库根目录核对结果。

```bash
.venv/bin/python - <<'PY'
import json
from pathlib import Path
root = Path("experiments/phase-3.1")
data = json.loads((root / "docker-validation.json").read_text())
assert len({r["run_id"] for r in data["runs"]}) == len(data["runs"]) == 2
for run in data["runs"]:
    assert [row["test"] for row in run["checks"]] == list(data["expected"])
    assert all(row["status"] == "PASS" and row["exit_code"] == 0 for row in run["checks"])
    print(run["run_id"], len(run["checks"]))
PY
```
