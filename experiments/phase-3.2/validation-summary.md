# 验收摘要

两个标签在验收时均指向 `sha256:f246f54560b48d7c8876092c440e8977c9a02fb0a182c99660357f32bb9b9084`。两次构建退出均为 0，首次 83.750 秒，复建 0.157 秒。两个 ID 不同，第一次的 ID 在标签更新后已不能按 ID 检索，因此未确认两次逐层完全相同。

两轮各 22/22，合计 44/44。每轮每端 19 个聊天请求产生 75 个审计事件，另有 3 个公开 GET。三个独立容器正常退出，重启后服务恢复。同一身份重启前 200、429，180 秒窗口内重启后 200。五种错误配置均退出 1。容器无挂载、测试结束无残留。详细统计见[报告](../../docs/phase-3.2-report.md)。

在仓库根目录核对证据与当前输入。检查只读本地文件，无需启动 Docker。

```bash
.venv/bin/python - <<'PY'
import json
from pathlib import Path
from scripts.docker.native import inputs
root = Path("experiments/phase-3.2")
manifest = json.loads((root / "build-manifest.json").read_text())
assert inputs() == manifest["input_sha256"]
parity = json.loads((root / "behavior-parity.json").read_text())
assert manifest["image_id"] == parity["image_id"]
for run in parity["rounds"]:
    assert run["host"] == run["container"]
    assert len(run["host"]) == run["total"] == run["matches"] == 22
PY
```
