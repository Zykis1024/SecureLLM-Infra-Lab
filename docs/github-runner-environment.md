# 一次 Ubuntu 托管作业的生命周期

[首次采样](../experiments/phase-4.1/environment-linux-amd64.json)来自 PR #16 的 linux 作业。发行版 Ubuntu 24.04，内核 7.0.0-1020-azure，amd64，可用 CPU 2，物理内存约 7.75 GiB，工作目录所在文件系统采样时可用约 11.79 GiB。调度到另一台机器后磁盘和软件补丁可能改变。

|阶段|实测或契约|核对方法|
|---|---|---|
|调度|Git 2.56.1、Bash 5.2.21、GNU Make 4.3|make platform|
|检出|PR 头 550609d，基线 ddae1e0，检出 dd0c4e8|比较事件、git rev-parse HEAD 及[日志摘录](../experiments/phase-4.1/github-actions-validation.json)|
|安装|Python 3.12.16，uv 0.13.1|先准备默认环境并运行 doctor-ci，再安装增强环境|
|作业目录|临时、可写，不依赖 Mac 路径|解释器、脚本与依赖按仓库相对路径查找，检查执行位，不要求特权写入|
|结束|首轮 linux 作业 70 秒，工作树无意外修改|检查步骤结论和最后的 git status，区分排队、作业及收尾|

托管作业结束后不依赖工作区保留数据。工具缓存可能预热，未单独测下载成本。push 取事件提交，手动触发应核对所选 ref，不能复用 PR 的临时合并身份。Linux 上观察到 Docker Engine 可响应、Compose 2.38.2、Buildx 0.39.1。本作业没有在它上面构建应用或执行 Compose。
