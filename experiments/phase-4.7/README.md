# 4.7 可复核观测

在项目根目录运行 `python3.12 -I -B experiments/phase-4.7/verify.py`。以受信的项目检出为前提，使用标准库复算清单，重建 CI 内容并验证本轮记录。见[实验报告](../../docs/phase-4.7-report.md)。

- run、artifacts、ci、dl 与 joint 分别记录工作流、传输元数据、两项单独的复核结果及联合结果。
- documents 保留生成 CI 清单所需的结构化输入。mac 与 linux 保留两平台脱敏的回环演练记录。原始传输 ZIP 只在验收时独立下载，不写入版本库。
- regression 给出同一工具提交的本机命令耗时和套件规模。negative 给出 make 进程退出值。0 代表原件通过，2 是预期拒绝时外层 make 的退出值。
- manifest 记录本目录其余文件的 SHA-256。清单随版本库分发，不能替代外部签名、GitHub 新鲜度核对或新版本实际运行。
