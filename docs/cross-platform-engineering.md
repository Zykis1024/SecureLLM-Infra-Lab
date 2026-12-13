# 跨平台设计与审查

[平台模块](../scripts/ops/platform_info.py)以运行中的 Python 观测系统，统一 arm64、aarch64 与 amd64、x86_64、X64 的表示。未知系统或架构保留 unknown，必要预检拒绝继续。RUNNER_OS 和 RUNNER_ARCH 是声明，不能切换实际平台或提高权限。CI=true 本身不能证明这是 GitHub 托管执行器。

|层次|入口|条件与失败|
|---|---|---|
|0 引导|platform、doctor-platform|可用 Python 3.12、Git、Bash、GNU Make、uv、项目文件，识别系统与架构|
|1 默认|setup、doctor-ci、check、test|再要求默认解释器与工具、锁及 pip check，未就绪返回缺项|
|2 增强|setup-all、doctor-python、verify-python|增强 SDK、两套环境、数据集与历史报告，生成本地证据|
|3 引擎|capabilities、doctor-docker|发现可选 CLI 不能代替 Desktop 正式预检|
|4 容器|build-current、verify-current|Mac 本地引擎、干净提交与发布记录，按发布批次回收|
|5 编排|integration-current、evaluate-current|服务网络、受控卷与动态端口，任务完成释放项目|
|6 历史|verify-historical|原始固定镜像与对应输入，保留原件|

## 可移植性取舍

macOS 的 sysctl 与 Linux 的 /proc 各自按系统读取。内存与磁盘观测失败保留 null。Linux 只有在可确定 cgroup v2 可见根为当前组时才记录 memory.max，未遍历父级约束。未知端点不发起 Docker 连接。现有 Desktop 验证仍要求原生 Apple Silicon，独立 Docker 脚本沿用原门槛。

BSD 与 GNU 的 sed 原地编辑、date 参数、stat 格式、readlink 和 timeout 可用性不同。核心逻辑使用 pathlib、shutil、subprocess 和 tempfile，命令使用参数数组。Make 调度固定目标，不依赖 Bash 关联数组或 GNU Make 4 专有语法。引号保护带空格的路径，大小写和换行符仍需以 Linux 检出为准。

文件锁、信号、进程组与 /bin/bash 都依赖 POSIX。没有支持 Windows 的承诺。Docker 镜像内部 /proc 探针读的是容器内进程。平台观测、宿主硬件与目标镜像架构应分别保存。
