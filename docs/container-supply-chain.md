# 从 Dockerfile 到物料清单

查看 [Dockerfile](../Dockerfile) 的两个上游引用。uv 工具与 Python Bookworm 基础镜像均固定摘要。依赖由 [uv.lock](../uv.lock) 选择，三个 builder 分别安装最小运行集合、NeMo extra 和评测所需依赖。构建器内的 uv 与依赖下载缓存不作为应用工具复制进运行层。

[输入选择](../scripts/docker/images.py) 只取必要文件。构建前同时检查 Git 提交字节和磁盘内容。镜像内探针核对应用与配置文件，Evaluation 另检查评测数据与来源。实际容器再核对只读根、运行用户和资源限制。

[物料生成器](../scripts/docker/inventory.py) 按 Python 库、dpkg 包、应用和解释器四部分形成 CycloneDX 1.6 JSON。组件数等于两个软件包集合的数量加二。对照时比较名称、架构和版本，保留时间戳与随机序列号，但不要求不同运行的 SBOM 原始文件摘要相等。

[历史物料清单](../experiments/phase-3.4/sbom/)与[当前实验](../experiments/phase-3.7/)分开归档。当前记录用于识别本机实际构建与安装组成。未进行外部镜像发布、签名或独立第三方证明。物料清单不提供安全性保证。
