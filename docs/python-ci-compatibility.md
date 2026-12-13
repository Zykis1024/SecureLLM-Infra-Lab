# 同一份依赖锁如何在两个系统落地

[项目声明](../pyproject.toml)给出 Python 和可选依赖约束，[锁文件](../uv.lock)固定解析结果。看 [Wheel 文件名统计](../experiments/phase-4.1/dependency-compatibility.json)时不能把不同标签的计数相加。选包时先评估环境标记，再看解释器版本、ABI、系统和架构。纯 Python 的通用 Wheel 可跨系统，pydantic-core 等原生扩展要有匹配文件。本轮在 Mac 3.12.15 与 Ubuntu 3.12.16 独立验证，未改锁。

```bash
make doctor-platform
make setup
make doctor-ci
make setup-all
make doctor-python
make verify-python
make test-nemo
.venv-nemo/bin/python -B -m scripts.ops.sdk_evidence
```

setup 调用 uv sync --locked --no-build，增强同步另加 --extra nemo，两套解释器分别运行 uv pip check。锁过期或目标平台缺二进制文件时保留失败，检查包的版本与标签。不要复制虚拟环境或在验收中自动改锁。verify-python 检查 Ruff 0.17.7、编译、Shell、依赖、pytest 9.2.0、数据集和历史复现。默认 686 项，增强 704 项含 18 项 NeMo，重跑专项不增加唯一用例数。

[SDK 采样器](../scripts/ops/sdk_evidence.py)通过应用评测入口对照两种模式。Ubuntu 及独立 ARM 容器均得到 Native 60 条、55 次 Mock 调用、0 个 SDK 事件，Hybrid 60 条、50 次调用、100 个事件。事件是执行观测值，不能当作命中率或模型性能。版本 0.25.0 的实际运行证据强于只读包版本。
