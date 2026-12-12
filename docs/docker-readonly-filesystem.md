# 只读根目录下，报告写到哪里？

镜像层在两组中都保持只读。基线容器可以把改动写入自己的可写层，加固组将根挂载设成只读。`/app`、`/app/config`、`/app/.venv` 随之只读。验证同时检查 ReadonlyRootfs 与进程看到的根挂载标志，并确认 Python 能读取策略。独立挂载仍有自己的写权限。

|位置|作用与生命周期|
|---|---|
|`/tmp`|加固组挂载 64 MiB tmpfs，rw、nosuid、nodev、noexec、1777。HOME 和临时目录指向这里。sticky 位限制不同用户删除他人的文件。停止后不能依赖内容保留|
|`/results`|加固导出任务单独绑定宿主本轮临时子目录，按任务新建，权限 0700。写入 report，退出后复制到本次实验目录。临时目录随上下文退出清理|
|`/first`、`/second`|加固复核任务只读挂载两次已导出的结果，无需重新生成报告|
|`/tmp/report`|基线写在容器层，退出后、移除前用 docker cp 导出|

Python 导入可能写字节码，依赖库也可能写临时文件。镜像禁写字节码，解释器和依赖来自构建阶段。tmpfs 的上限不等于已占用量，内存页可能交换到磁盘。`noexec` 也不保证脚本内容无法被解释器读取。参见 [tmpfs](https://docs.docker.com/engine/storage/tmpfs/)。

## 为什么使用短期绑定

[Bind mount](https://docs.docker.com/engine/storage/bind-mounts/) 可让宿主按实验编号读取文件。Volume 由 Docker 管理，适合需要独立保留的数据。本轮没有创建卷，没有把项目根目录或 Docker socket 提供给容器。宿主导出目录必须位于本次实验下，路径不能经符号链接间接解析。

验收要同时看到非 root 写入成功、两轮目录互不覆盖、文件集合与历史一致及结果摘要匹配。单模式额外带有顶层 report.md 和 summary.json。详见[实现](../scripts/docker/hardening.py)和[挂载记录](../experiments/phase-3.4/filesystem-validation.json)。
