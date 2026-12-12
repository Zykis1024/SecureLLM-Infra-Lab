# 实验 A · 2026-12-12

[主轮报告](report.md) · [对照明细](comparison.csv) · [全部偏差](discrepancies.csv) · [复验](repeat/report.md) · [实验解释](../../docs/phase-2.6-report.md)

数据冻结于 `87639e7`，执行代码为 `2f10bf7`。两轮均在干净工作区顺序执行。主轮和 repeat 各保存独立清单及无正文的逐例观测。Git 对完全相同的对象去重。结果目录只读使用，重建时请复制到 artifacts 下。

在项目根目录核验归档，只需要默认开发环境。

```bash
.venv/bin/python -m evaluation reproduce --first experiments/phase-2.6 --second experiments/phase-2.6/repeat
```

[运行手册](../../docs/security-evaluation.md)说明如何从冻结样本重跑两轮。该集合仅验证已配置的合成规则。
