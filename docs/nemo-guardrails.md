# 本地运行 NVIDIA NeMo Guardrails

## 本项目使用了什么

NVIDIA 是提供计算硬件与 AI 软件的技术公司。NeMo 是其 AI 技术体系。这里安装的是 [NeMo Guardrails Python 库](https://github.com/NVIDIA-NeMo/Guardrails)，负责在应用处理消息的特定环节执行检查。我们没有安装模型训练框架、训练模型或使用 GPU。明确规则可在 CPU 上实现，语义分类若选用外部模型则需要另行部署、授权与核算资源。

Rail 是挂在某个处理环节的规则。下表区分框架概念和本次实际启用范围。

|环节|作用|本项目|
|---|---|---|
|Input|检查用户输入|内置 regex check input|
|Output|检查生成回复|内置 regex check output|
|Dialog|约束对话流程|未使用|
|Retrieval|检查检索到的片段|未接入检索|
|Execution|约束动作执行及返回|未配置动作|
|Tool call / result|检查工具调用与结果|IORails 的独立检查接口支持这些方向，本项目未启用|

[官方 Python API](https://docs.nvidia.com/nemo/guardrails/latest/run-guardrailed-inference/using-python-apis/overview)中 RailsConfig 管理配置，Guardrails 选择执行引擎。0.25.0 已弃用 LLMRails。项目构造 Guardrails 时显式要求 require_iorails=True，检查实际类型为 IORails，不能切换引擎后继续运行。

[Colang](https://docs.nvidia.com/nemo/guardrails/v0.25.0/configure-guardrails/colang) 是描述对话、事件和流程的语言。1.0 常见于传统对话流，2.x 面向事件驱动流程。0.25.0 已弃用这两代运行时。当前只配置内置输入输出流，不编写 Colang 或执行配置目录中的 Python 扩展。

## 一次真实检查

1. 按 [README](../README.md) 安装 nemo extra。在[适配器](../app/security/nemo.py)中读取[受控标记](../config/nemo/markers.yaml)。文件仅定义版本和两个字面值。
2. 适配器通过 re.escape 转义标记，构建两套 [regex_detection](https://docs.nvidia.com/nemo/guardrails/v0.25.0/configure-guardrails/guardrail-catalog/third-party/regex) 模式和对应 flows。models 为空。用 RailsConfig.from_content(config=...) 加载。匹配由 NeMo 内置规则执行。
3. [check_async](https://docs.nvidia.com/nemo/guardrails/latest/run-guardrailed-inference/using-python-apis/check-messages) 只运行所选阶段。显式传入 RailType.INPUT 或 OUTPUT，避免依靠消息角色自动选择方向。同步 check 不用于 FastAPI 请求协程。生成、重试和超时仍由网关负责。
4. 输入传入已脱敏、角色顺序不变的消息副本。该输入正则实际检查最后一条 user 的正文。模型的完整回复单独以 assistant 消息传入，历史消息不会被作为本次输出。SDK 对空文本跳过正则匹配。
5. 当前固定版本返回 RailsResult。只接受内容保持一致的 PASSED，或同时具有预期规则名和原因的 BLOCKED。MODIFIED、未知结果、组件失败和非预期的规则元数据均中止请求。只将受控决定写入审计。
6. 支持多应用独立实例和显式关闭。使用 `.venv-nemo/bin/python -m pytest -q -W error integration` 检查真实 SDK 调用、临时配置切换、并发及边界。详见[实测环境](nemo-compatibility.md)。

## 日志与限制

NeMo 调试日志可能包含正文，正则命中信息也可能含模式。混合模式仅调整 SDK 日志域，过滤已加载模块及正则动作模块的低级别日志，将警告及以上转换为固定告警，清除原参数和异常。启动前设置进程级 NEMO_GUARDRAILS_NO_USAGE_STATS=1，见[遥测说明](https://docs.nvidia.com/nemo/guardrails/latest/resources/telemetry)。这些设置影响同一进程内的其他 NeMo 实例。额外插件、代理和外部日志处理器需单独验证。

本阶段只验证确定性标记。语义理解、真实模型、检索与工具检查、流式输出、跨节点状态均未验证。升级时需重新验证官方 API、引擎类型、警告处理、结果字段和日志行为，不能只改版本号。
