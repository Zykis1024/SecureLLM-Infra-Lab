# 主分支集成证据

- [集成清单](integration-manifest.json)保留远程起点、共同祖先、各 PR 原始比较基线、头提交、合并父提交、文件树、增量和 GitHub Actions 运行编号。#1 的 original_parent 是开发时的共同祖先，实际合并时以 first_parent 为准。
- [回归摘要](regression-summary.json)中的 pytest 集合有重叠。loopback 按聊天请求计数，不含健康检查。两个提交分别代表集成前完整功能分支、六次合并后的 main。
- [实验比较](evaluation-comparison.json)记录两轮执行身份、共同条件和 19 份稳定文件的 SHA-256。相对文件名以[历史主轮](../phase-2.6/)为根。新轮次的完整结果保留在本地已忽略目录。
- [验收报告](../../docs/phase-2.7-report.md)解释统计范围。[集成记录](../../docs/git-integration-plan.md)给出复核办法。

在项目根目录核对稳定文件。下列命令只读取受版本控制的内容。

```bash
.venv/bin/python - <<'PY'
import hashlib, json
from pathlib import Path
expected = json.loads(Path("experiments/phase-2.7/evaluation-comparison.json").read_text())
for name, digest in expected["matching_sha256"].items():
    path = Path("experiments/phase-2.6") / name
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, name
print(len(expected["matching_sha256"]), "files matched")
PY
```

要重新运行，请按[实验手册](../../docs/security-evaluation.md)选用新目录。跨提交比较需分别核对清单和稳定文件，保留原始运行 ID、时间及提交。
