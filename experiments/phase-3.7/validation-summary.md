# 运行摘要

两次 verify-final 均通过，命令耗时中位数 385869.584 ms。独立克隆 verify-current 完成，原始固定镜像的 verify-historical 另行通过。每次完整 Compose 验收均匹配 184 项，10 个临时项目均完成回收。

宿主对照、评测和离线套件有重叠。镜像身份差异与依赖、文件和行为一致性分别记录。参见[详细矩阵](../../docs/docker-acceptance-matrix.md)和[性能原始值](command-measurements.csv)。
