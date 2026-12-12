# 从可写目录到可复核报告

根文件系统只读，通常随容器删除失去的可写层在这里无法保存报告。`/tmp` 是 64 MiB 的 tmpfs，用于短期文件。客户端只读 bind 指向宿主的两个特定文件，源路径必须存在。离线评测另用 Docker 管理的具名卷 `evaluation-results`。

## 写入与复核

1. 空卷挂载到镜像原有的 `/var/tmp`，利用本机 Docker 的空卷初始化行为。该目录由 root 持有，权限 01777，允许不同用户建子目录并限制删除他人文件。每个自动项目新建卷，写入者使用 65532:65532，在 `/var/tmp/<run_id>/{native,hybrid,first,second}` 分开保存。已有卷或其他驱动的初始权限可能不同。
2. 写入容器退出并移除后，另一容器只读挂载。读取脚本核对有效身份、只读标志、实验目录所有者与路径，拒绝符号链接。宿主通过标准输出导出文本，按相对路径重建，逐文件计算 SHA-256。
3. 第一轮完成后执行普通 down，确认卷仍在，重建读取器比对全部摘要。第二轮后执行双轮 reproduce 并重读第一轮，防止覆盖。对照历史时只比较确定性内容，实验编号等元数据可以变化。
4. `./scripts/docker/compose.sh storage-test` 输出目录中的 reports 留在被忽略的本地目录。临时卷经归属核对后单独清除。长期归档采用[清单](../experiments/phase-3.5/volume-persistence.json)和[评测数据](../experiments/phase-3.5/evaluation-validation.json)。正式业务卷若需长期保存，应另设备份和保留策略。

参考 [Docker Volumes](https://docs.docker.com/engine/storage/volumes/) 和 [down](https://docs.docker.com/reference/cli/docker/compose/down/)。
