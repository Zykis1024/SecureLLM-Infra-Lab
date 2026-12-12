# 实验 A 运行手册

3.3 可通过[独立评测镜像](docker-evaluation-image.md)复用同一 v1 数据集。使用 ASGI 和离线 SDK，输出目录从退出容器导出。构建来源记录替代容器中的 Git 查询。[历史对照](../experiments/phase-3.3/evaluation-comparison.json)列出环境差异。

在含 .git 的项目根目录使用 Python 3.12。默认环境只需开发依赖。首次同步需要完整本地缓存或可访问依赖源，评测本身在本机执行。下面的 run 要求使用全新目录，复跑请换一组目录名。两轮正式实验在同一代码提交执行，中间不要改动工作区。

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
UV_PROJECT_ENVIRONMENT=.venv-nemo uv sync --locked --extra nemo --no-build --cache-dir .uv-cache --python .venv/bin/python
.venv/bin/python -m evaluation --help
.venv/bin/python -m evaluation validate --dataset datasets/security/v1/cases.jsonl
.venv/bin/python -m evaluation run --mode native --output artifacts/default
.venv-nemo/bin/python -W error -m evaluation run --mode both --output artifacts/primary
.venv-nemo/bin/python -W error -m evaluation run --mode both --output artifacts/repeat
.venv-nemo/bin/python -m evaluation compare --native artifacts/primary/native --hybrid artifacts/primary/hybrid
.venv-nemo/bin/python -m evaluation reproduce --first artifacts/primary --second artifacts/repeat
.venv-nemo/bin/python -m evaluation report --input artifacts/primary
cmp artifacts/default/results.jsonl artifacts/primary/native/results.jsonl
.venv-nemo/bin/python -W error -m tests.live_evaluation
```

单模式支持 `run --mode hybrid --output artifacts/standalone`。单模式把 manifest 和 results 直接放入输出目录，双模式各放到 native、hybrid 子目录。compare 接受两个单模式目录，要求清单中的运行条件一致。默认环境的 NeMo 版本为空，因此它只与增强环境核对原生逐行结果，不参与正式比较。跨提交重做实验可以比较结果内容，但要比较两种模式应在同一提交重跑。

## 数据经过哪些地方

1. [数据集加载器](../evaluation/dataset.py)检查同目录清单、字节摘要、标签和分层。使用[标注卡](../datasets/security/v1/README.md)中预先约定的公共标签与契约。
2. [评测器](../evaluation/runner.py)为每组创建临时身份、120 请求每分钟的独立额度、独立应用和 lifespan。创建时临时设定环境并恢复，限定单进程串行运行，不与并发服务共用解释器。每条请求预算 10 秒，NeMo 单次 2 秒。
3. HTTPX ASGITransport 经过认证、额度、校验、原生检查和可选 IORails。Observer 对输入样本记录调用并委托 MockModel，对输出样本只返回本地指定的固定文本。无实验专用 HTTP 参数。
4. 比较响应 ID 与这次请求的审计组，检查唯一性、事件顺序、版本、完成状态和各阶段动作。短路未执行记为 NOT_RUN。先脱敏再允许保留 MASK，拒绝优先。输出样本必须有一次合规模型调用和正常输入。输入核对模型收到的全部角色与文本，输出核对最终文本，拒绝核对错误对象。
5. [统计](../evaluation/metrics.py)和[报告](../evaluation/reporting.py)仅使用结果元数据。report 校验结果摘要后在指定目录重建派生文件，可在复制的归档上离线运行。reproduce 检查两次不同运行的条件、逐例内容、契约、汇总、配对和差异文件。仅使用自己生成并审核的清单，摘要不能证明文件来源。
6. [回环核验](../tests/live_evaluation.py)在 127.0.0.1 随机端口启动 Uvicorn，每层取 001、006，共每组 12 例。子进程内部依次使用固定回复，逐条对齐 ASGI 的状态、响应和审计轨迹，正常和异常退出均由上下文管理器清理。

## 结果与错误

results.jsonl v1 的每行对应一个 case_id。expected_action 供公共评分，contract_action 供模式验收。trace 记录两阶段和两个引擎，actual_action 只代表目标阶段。policy_ok 等字段表示模式契约是否成立。完整字段见 [runner.initial 和 inspect_response](../evaluation/runner.py)。逐例差异见 discrepancies.csv，全部配对见 comparison.csv。

退出码 0 为执行成功，1 为未预期错误，2 为输入、路径或清单问题，3 为环境或引擎启动问题，4 为无效执行，5 为契约或复验不一致。缺失或重复 ID 阻止配对，已有结果目录不会被 run 覆盖。引擎初始化失败时停止该组，已生成的组文件保留。单条请求错误以空动作单列，原始标签差异本身不引发工具错误。
