# 两个终端同时启动会怎样

幂等性的判断依据是最终状态。重复 `make setup-all` 校验同一锁，重复同模式 up 返回已有健康服务，重复 down 返回 NOT_STARTED。诊断时间、端口与 run ID 可以不同。restart 和 recreate 明确要求改变运行状态，不能按只读调用理解。

[core.py](../scripts/ops/core.py) 对当前检出的 artifacts/phase-3.6 目录描述符加排他 flock。每 80 ms 尝试一次，默认最多约 4 秒。关闭描述符后释放。锁对象独立于手动记录文件，所以更新记录时的重命名不会使锁失效。setup、format、clean 与手动服务操作共用这把锁。不同终端中的 Make 进程不共享 .NOTPARALLEL 的调度器。

持锁后先检查旧记录，再把 run、selection、manager 和 context 写到同目录临时文件，flush 和 fsync 后用 os.replace 发布。读者看到完整新旧版本之一。中断后仍可能出现记录存在但服务未就绪。此时查询 status，验证归属后再 down。损坏的记录保留现场，旧脚本的记录交由原脚本处理。

实机实验同时提交两次 up-dual，比对项目与容器数量，再运行独立 integration 比对前后的手动 ID。结果见[实验摘要](../experiments/phase-3.6/README.md)。[离线测试](../tests/test_operations.py)另用子进程检查互斥和释放，用模拟异常检查启动回滚。此锁不协调旧脚本、其他克隆、外部 Docker 操作者或并行测试与依赖安装。不要一边改动环境一边跑验收。
