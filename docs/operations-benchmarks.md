# 本地命令耗时对照

目标是评估从独立脚本切换到 Make 后的端到端等待时间。机器为 Apple Silicon M5、24 GiB、10 核，Desktop 引擎为 Linux ARM64。工具提交 53bbe56。用 Python 单调时钟从创建命令进程前到收集退出结果后计时，单位 ms。无固定端口，固定镜像与运行策略。预检及配置各五轮，生命周期按模式各三轮，执行次序按轮次交替。仅计成功的第一次启动，重复 up 的复用时间另列在[原始命令表](../experiments/phase-3.6/command-measurements.csv)。

|入口|各组 n|脚本 min / median / max|Make min / median / max|中位差 ms|相对变化|
|---|---:|---:|---:|---:|---:|
|doctor-docker|5|530.963 / 558.64 / 619.318|777.635 / 828.983 / 866.334|270.343|48.39%|
|compose-validate|5|1039.207 / 1046.713 / 1062.238|1074.523 / 1084.313 / 1112.798|37.6|3.59%|
|up-native|3|8756.466 / 8764.103 / 9277.726|6450.184 / 6454.258 / 6746.321|-2309.845|-26.36%|
|up-hybrid|3|9578.218 / 9626.788 / 9668.731|6448.724 / 6452.352 / 6599.148|-3174.436|-32.98%|
|up-dual|3|14440.597 / 14548.837 / 15746.423|10805.596 / 10878.676 / 12080.544|-3670.161|-25.23%|
|status|9|761.582 / 773.684 / 1171.454|840.276 / 888.023 / 980.787|114.339|14.78%|
|down|9|1362.949 / 1422.643 / 1481.695|1496.868 / 1597.665 / 1712.853|175.022|12.3%|
|evaluate|1|11815.615 / 11815.615 / 11815.615|11839.712 / 11839.712 / 11839.712|24.097|0.2%|
|verify-compose|1|185646.087 / 185646.087 / 185646.087|191554.901 / 191554.901 / 191554.901|5908.814|3.18%|

环境对照为 scripts/docker/check-environment.sh 与 make doctor-docker。后者还检查本地文件和镜像来源。其余脚本用 scripts/docker/compose.sh 传入 validate、up native、up hybrid、up dual、status、down、evaluate 或 verify。状态和停止各取三种模式的九组正常样本，排除无项目的重复调用。

启动使用同一项目实现与合成契约，但原始脚本还运行完整的 Compose 配置矩阵，Make 手动入口使用源配置检查、归属复核、互斥和额外 HTTP 探测。需要完整配置检查时显式执行 make compose-validate。两者时间差不能直接解释为 Make 的调度开销。配置检查的路径最接近，但也包括 Python 启动、结果处理以及系统波动。

长操作与其他独立项目存在时间重叠。评测和完整 Compose 对照各一组，未控制 CPU 调频和缓存温度。没有据此推断生产吞吐、尾延迟或开发效率百分比。首轮单独 integration 历时 55.302 s，三种拓扑的 benchmark 约 116.633 s。完整验收各轮见[重复验证](../experiments/phase-3.6/repeated-workflow.json)。

## 复核一轮

```bash
time ./scripts/docker/compose.sh validate
time make compose-validate
time ./scripts/docker/compose.sh up native
time ./scripts/docker/compose.sh status
time ./scripts/docker/compose.sh down
time make up-native
time make status
time make health
time make down
```

先确认无其他手动项目并准备原始镜像。任一步失败先核对状态。下一轮交换入口顺序。记录退出状态、ID 与清理结果，再比较相同模式。完整测量数据见[统计表](../experiments/phase-3.6/performance-summary.json)。
