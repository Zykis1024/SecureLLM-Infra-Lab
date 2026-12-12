# Docker Desktop 验证入口

支持 macOS ARM64、Bash 3.2+、Python 3.12 与本机 Docker Desktop。3.1 探针仅用 Python 标准库，优先使用项目 .venv，回退到 python3。CLI 不在 PATH 时尝试用户安装目录及 Docker.app 的内置 CLI，不修改 Shell 配置。

```bash
./scripts/docker/check-environment.sh
./scripts/docker/smoke-test.sh
.venv/bin/python -m pytest -q -W error tests/test_docker_tools.py
```

1. [环境检查](check-environment.sh)只读。遇到未核实的上下文、端点、构建器覆盖或组件缺失会停止。仅支持本地 default 或 desktop-linux、Desktop 的 Linux ARM64 Engine 与内置 docker 驱动。
2. [冒烟测试](smoke-test.sh)先检查环境，再按需拉取三个官方镜像。使用临时构建、回环端口、网络、卷、只读目录与唯一标签。输出保存在 `artifacts/phase-3.1/`。Compose 仅解析临时配置。首次拉取需要网络与磁盘空间。
3. [离线测试](../../tests/test_docker_tools.py)以临时 CLI 替身验证失败路径，不需要运行 Docker。

PASS 表示断言通过，BLOCKED 表示前置条件未满足（退出 2），FAIL 表示本轮失败，SKIP 表示可选项目未执行。核心步骤失败即停止，后续未执行项不能计为通过。命令超时返回 124。成功须有最终 Result: PASS 和 cleanup 记录。

退出时先处理本轮容器，再清理网络、卷和临时镜像标签。若 Engine 中断或遇到不可捕获信号，按日志中的准确运行 ID 检查残留，恢复引擎后逐个核对所有权。禁止全局清理。参阅[完整操作与排错](../../docs/docker-validation.md)。

## Phase 3.3 · 三个目标

从项目根目录、干净 Git 工作树执行。按[快速开始](../../README.md)准备两个环境。Native 可单独运行，Hybrid 对照用 .venv-nemo。Shell 入口先校验本机上下文和平台。

```bash
./scripts/docker/build-images.sh all
./scripts/docker/inspect-native.sh
./scripts/docker/test-native.sh
./scripts/docker/inspect-hybrid.sh
./scripts/docker/test-hybrid.sh
./scripts/docker/inspect-evaluation.sh
./scripts/docker/test-evaluation.sh
./scripts/docker/benchmark-images.sh all
./scripts/docker/verify-reproducibility.sh all
```

- build-images、benchmark-images、verify-reproducibility 接受一个可选目标 native、hybrid、evaluation 或 all，默认 all。build-native、build-hybrid、build-evaluation 是单目标快捷入口。单目标脚本不接受额外参数。
- [构建器](images.py)按清单提取已提交字节，将候选加载本地。通过 inspect 和应用验收才能切换别名。[检查器](native.py)按镜像 ID 断网核验平台、依赖、用户、入口及文件。固定标签冲突时先复查归属。
- [服务测试](runtime.py)配合[行为对照](parity.py)执行两轮 HTTP、三次新建、重启和五种配置错误。[批任务](batch.py)导出容器结果并复核历史归档。
- [基准与复建](benchmark.py)分别测量缓存和独立构建。会产生网络下载和本地缓存。两次独立构建均观察完成后才移除试验标签。
- 每次输出 artifacts/phase-3.3/ 下的独立目录，检查退出码和清理记录。CLI 失败保留非零状态，参数错误 2，子进程超时 124，INT 与 TERM 分别为 130、143。异常仅显示位置、操作或类型。
- 中断时按准确的 lab.securellm.phase33 运行 ID 检查容器，按来源、目标、版本或父提交核实 trial 标签归属。保留正式版本和历史基线。不要全局清理。

## Phase 3.4 · 运行约束

从仓库根目录执行。validate 离线运行，其他动作要求本机保留[正式镜像](../../experiments/phase-3.3/build-manifest.json)并通过环境预检。镜像身份不符时停止，不自动拉取或重建。完整对照使用 .venv-nemo，Native 单目标可使用默认环境。

```bash
./scripts/docker/runtime.sh validate
./scripts/docker/runtime.sh inspect all
./scripts/docker/runtime.sh test all
./scripts/docker/runtime.sh compare all
./scripts/docker/runtime.sh inventory all
```

后四条的 all 可改为 native、hybrid 或 evaluation。inspect 使用短期加固实例，test 执行加固验收，compare 对照两组并汇总时间，inventory 生成本机组件清单和 CycloneDX。标准 Schema 校验是独立的归档步骤。参数错误退出 2，超时 124，校验失败非零。按 lab.securellm.phase34 标签区分运行。失败后保留本轮证据，检查 artifacts/phase-3.4 对应运行目录和错误位置。详见[配置说明](../../docs/docker-runtime-configuration.md)。

## Phase 3.5

从仓库根目录执行 `./scripts/docker/compose.sh` 加下列参数。启动前查看[前置条件](../../README.md)与[模式](../../docs/docker-compose-profiles.md)。

|参数|作用|
|---|---|
|validate|检查文件、镜像输入摘要、解析结果与 profile 矩阵|
|up native / up hybrid / up dual|手动项目，自动验证客户端，网关留在后台|
|status / down|查手动地址或回收这个项目。若无记录则提示，无全局清理|
|test 或 integration 加 native、hybrid、dual|同一套两轮三通道检查|
|inspect 加 native、hybrid、dual、all|一次运行，all 指两种网关。还会采样并清理|
|compare|两轮三拓扑对照|
|benchmark|三轮计时、独立 Docker 参照和第三轮生命周期|
|lifecycle|双服务定向替换和采样|
|evaluate / storage-test|完整离线卷复核与导出|
|verify|组合正式实验|

退出码 2 表示参数错误，超时或检查失败返回非零。自动运行以独立项目清理，失败时先保留诊断并核对标签，避免按前缀删除资源。手动项目状态在忽略目录的 manual.json，仅含运行编号和选择。更改工作树前先 down。观察文件在 artifacts/phase-3.5 下，默认不入库。

## 统一运维入口

根目录 make help 列出目标。[操作手册](../../docs/operations-runbook.md)区分独立构建与历史复现。旧手动项目请继续用原始 compose.sh status 与 down 管理。不要用两个启动器同时操作同一项目。

## 当前镜像选择

catalog.py 临时传入已核验的镜像集合，退出后恢复。独立脚本仍走历史选择，日常请从[当前工作流](../../docs/docker-workflows.md)开始。
