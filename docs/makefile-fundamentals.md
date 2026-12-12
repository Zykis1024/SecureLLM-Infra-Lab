# 从一条 make 命令读懂 Makefile

在仓库根目录运行 `make`。GNU Make 读取 [Makefile](../Makefile)，选择第一条普通规则 help。awk 从标注生成目录。此时无需虚拟环境，也没有启动 Docker。`make -n up` 可以先看配方，打印出的命令不代表服务已启动。

`目标: 前置条件` 的下一行通常由一个真正的 Tab 引出配方。对文件目标，缺少目标或前置文件更新时会重建。这里目标是动作。[.PHONY](https://www.gnu.org/software/make/manual/html_node/Phony-Targets.html) 让同名文件不影响执行。例如工作区出现 test 文件也不能跳过测试。`check` 的顺序在 [任务表](../scripts/ops/tasks.py) 中组织，便于统一记录失败，不能靠 Make 的时间戳推断依赖通过。

`$@` 由 Make 展开为当前目标名。帮助中的 `$$0` 传到 awk 成为 `$0`。通常各配方行有[独立的 shell](https://www.gnu.org/software/make/manual/html_node/Execution.html)，这里使用单条 exec 进入 Bash。TAIL 以原始变量值导出给 Python，由十进制规则校验。切勿把用户文本直接拼入配方。仅对可信代码库运行 Make。

使用系统 GNU Make 3.81、/bin/sh 与 Bash 3.2。没有依赖 .ONESHELL、关联数组或 GNU 专有 sed。`.NOTPARALLEL:` 限制同次调用，独立终端还要靠进程锁。[Make 的失败处理](https://www.gnu.org/software/make/manual/html_node/Errors.html)会改变外层退出码，自动化需要原码时看子命令 JSON。
