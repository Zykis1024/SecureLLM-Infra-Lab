# Phase 4.6 工具头实验

在受信仓库根运行 `python3.12 -I -B experiments/phase-4.6/verify.py`。仅需 Python 3.12 标准库及仓库中的 scripts/ops/delivery_record.py。程序读取项目内受信验证器，不调用 Git、Docker 或 API。自带清单不能独立证明作者身份。

baseline 记录工具提交及原始分支观测，mac 与 linux 是实际隔离交付记录，run 和 artifacts 为作业与制品摘要，ci 与 dl 为两份回执，regression 区分夹具、真实回环和未执行的外部发布。Mac 使用开发头，Linux 使用 PR 测试合并，树相同。详见[报告](../../docs/phase-4.6-report.md)。
