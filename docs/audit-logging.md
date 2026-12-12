# 请求追踪与安全审计

## 从响应头找到决策

聊天请求进入 [ChatContext](../app/observability/request_context.py) 时会得到服务端生成的 UUID v4。请求头中同名值不会参与生成。中间件在参数校验前创建请求专属状态，把 ID 写入 HTTP 响应头 `X-Request-ID`。成功响应中的 `chatcmpl-…` 仍标识一次聊天结果。拒绝和校验错误也有请求 ID。

默认审计输出是 stdout 上的 JSON Lines，每条事件一行。Uvicorn 的启动等运行消息走 stderr。按 [README](../README.md) 使用 `--no-access-log`。不要把用户正文、查询参数或完整 HTTP 报文加入日志。调试时从响应头取出请求 ID，在审计流中按 `request_id` 等值分组，勿依赖相邻行。

### Phase 2.3 历史实测记录（v1）

以下三行来自本机 Swagger UI 的一次输入脱敏请求，HTTP 200。实际响应头为 `X-Request-ID: 2ff9e590-4029-4caa-b89e-559fe24ffabb`。

```jsonl
{"event_schema_version":1,"timestamp":"2026-12-12T04:50:37.541+00:00","event_type":"security_decision","request_id":"2ff9e590-4029-4caa-b89e-559fe24ffabb","policy_version":"1.0.0","stage":"INPUT","action":"MASK","policy_ids":["EMAIL_MASK"],"reason_code":"input_masked"}
{"event_schema_version":1,"timestamp":"2026-12-12T04:50:37.541+00:00","event_type":"security_decision","request_id":"2ff9e590-4029-4caa-b89e-559fe24ffabb","policy_version":"1.0.0","stage":"OUTPUT","action":"ALLOW","policy_ids":[],"reason_code":"output_allowed"}
{"event_schema_version":1,"timestamp":"2026-12-12T04:50:37.542+00:00","event_type":"request_completed","request_id":"2ff9e590-4029-4caa-b89e-559fe24ffabb","policy_version":"1.0.0","stage":"REQUEST","status_code":200,"duration_ms":0.857,"outcome":"SUCCESS"}
```

## 历史事件结构 v1

|字段|类型|用途|
|---|---|---|
|event_schema_version|整数|事件格式版本，当前 1|
|timestamp|字符串|UTC ISO 8601 时间，含时区，毫秒精度|
|request_id|字符串|服务端 UUID，各阶段共享|
|policy_version|字符串|该实例加载的策略版本|
|event_type|字符串|security_decision、security_check_failed、request_completed|
|stage|字符串|INPUT、OUTPUT、REQUEST|
|action|字符串|决策事件专用，ALLOW、MASK、BLOCK|
|policy_ids|字符串数组|决策事件专用，按注册顺序去重，允许时为空|
|reason_code|字符串|阶段前缀 input 或 output，接 _allowed、_masked、_policy_blocked、_check_failed|
|status_code|整数|完成事件专用，实际发出的 HTTP 状态|
|duration_ms|数字|完成事件专用，perf_counter 从进入中间件到应用返回的耗时，含检查与先前审计写入|
|outcome|字符串|完成事件专用，见下表|

失败事件没有伪造的动作和命中 ID。完成事件只包含公共字段和末三项。事件使用固定字段和受控值构造，格式化前不接收请求体、回复或异常对象。

## v1 单次请求的顺序

|情形|INPUT|OUTPUT|完成结果|
|---|---|---|---|
|正常|ALLOW|ALLOW|200 SUCCESS|
|输入脱敏|MASK|ALLOW|200 SUCCESS|
|输出脱敏|ALLOW 或 MASK|MASK|200 SUCCESS|
|输入拒绝|BLOCK|未执行|403 POLICY_BLOCKED|
|输出拒绝|ALLOW 或 MASK|BLOCK|403 POLICY_BLOCKED|
|格式或字段错误|未执行|未执行|400 INVALID_JSON 或 422 INVALID_REQUEST|
|模型失败或超时|ALLOW 或 MASK|未执行|502 MODEL_ERROR 或 504 MODEL_TIMEOUT|
|输入检查异常|检查失败|未执行|503 CHECK_UNAVAILABLE|
|输出检查异常|ALLOW 或 MASK|检查失败|503 CHECK_UNAVAILABLE|
|响应开始前的其他受控异常|保留已发生事件|保留已发生事件|500 INTERNAL_ERROR|

一次模型补试共用同一输入决策。只对最终成功生成的结果检查一次。不同请求的行可以交错，每个正常完成的请求尝试写入一次完成事件。取消或传输中断可能没有完成事件。已开始发送的响应不重发。

## 隐私、故障与后续

- 禁止记录用户和模型正文、处理后的正文、消息对象、配置值原文、异常详情、身份凭据、请求头、查询参数、IP、内容指纹及个人路径。版本和规则 ID 属于受控元数据。演示数据只使用合成样本。
- 实例持有的是输出函数，每次请求单独创建审计对象。默认单行写出并刷新，无全局 handler 注册、请求缓存或正文缓冲。可注入 `audit_sink` 捕获序列化结果。
- 编码或写入失败时仅尝试向 stderr 写固定 `audit_write_failed`。不会更改已决定的响应、补试模型或递归调用失败的输出函数。可能丢失事件，慢输出可能阻塞事件循环。没有持久化、不可抵赖、防篡改或合规保证。
- 验收覆盖应用、测试进程与本地 Uvicorn。代理、客户端自身的调试日志和外部采集系统需独立评估。用 `.venv/bin/python -m tests.live_audit` 复验真实 stdout 和 stderr。
- 未来可用 OpenTelemetry 关联跨服务调用。Prometheus 指标只使用阶段、动作等有限标签，逐请求 ID 留在日志或追踪数据中。Grafana 可展示聚合趋势。当前没有部署这些系统。

## Phase 2.4 及当前 native 事件结构 v2

event_schema_version 变为 2，内容规则的 policy_version 单独演进。消费者先区分版本。每条记录仍有 timestamp、request_id、event_type、stage、policy_version。认证成功的事件及其所有后续事件增加服务端 client_id。缺失认证、无效认证或认证异常时省略该字段。相同身份可以有多个独立请求。

- authentication_decision 记录 SUCCESS 或 REJECTED。authentication_failed 表示组件异常。
- rate_limit_decision 记录 ALLOWED 或 REJECTED，同时记录 limit、判定后 remaining、window_seconds。仅超额拒绝有 retry_after_seconds，与响应头 Retry-After 同为整数秒。rate_limit_failed 表示组件异常，不能据此推断剩余额度。
- 两种组件故障均记录 COMPONENT_FAILED。沿用 security_decision 与检查失败事件。完成分类依请求上下文确定，无需读取响应正文。

|场景|实际执行顺序，最后尝试写 request_completed|完成分类|
|---|---|---|
|成功或脱敏|认证通过 → 额度通过 → INPUT → OUTPUT|SUCCESS|
|无可信身份|认证拒绝|UNAUTHENTICATED|
|额度耗尽|认证通过 → 额度拒绝|RATE_LIMITED|
|认证异常|authentication_failed|AUTHENTICATION_UNAVAILABLE|
|限流异常|认证通过 → rate_limit_failed|RATE_LIMIT_UNAVAILABLE|
|参数错误|认证通过 → 额度通过|INVALID_JSON 或 INVALID_REQUEST|
|内容拒绝或检查异常|两次准入决定 → 直到发生拒绝或异常的阶段|POLICY_BLOCKED 或 CHECK_UNAVAILABLE|
|模型失败|两次准入决定 → INPUT|MODEL_ERROR 或 MODEL_TIMEOUT|

审计输出失败不改变认证与限流决定。禁止记录原始凭据、任何片段、校验摘要或完整环境。request_id 是高基数标识，client_id 的数量也会随规模增长。两者留在受控日志，凭据和摘要绝不用于指标标签。未来聚合可按有限状态码、阶段和结果统计。

### 已审查的 v2 实测样本

来自 tests.live_access 在回环地址的一次运行，依次为 401、200 和 429，按请求选取完整事件。只保留安全元数据。

```jsonl
{"event_schema_version":2,"timestamp":"2026-12-12T05:10:56.808+00:00","event_type":"authentication_decision","request_id":"c92d520c-9480-4854-9d1d-a0158ba11726","policy_version":"1.0.0","stage":"AUTHENTICATION","outcome":"REJECTED","reason_code":"authentication_rejected"}
{"event_schema_version":2,"timestamp":"2026-12-12T05:10:56.808+00:00","event_type":"request_completed","request_id":"c92d520c-9480-4854-9d1d-a0158ba11726","policy_version":"1.0.0","stage":"REQUEST","status_code":401,"duration_ms":0.131,"outcome":"UNAUTHENTICATED"}
{"event_schema_version":2,"timestamp":"2026-12-12T05:10:56.809+00:00","event_type":"authentication_decision","request_id":"6fc08fd9-3121-4ae7-8086-21e3f76ed94e","policy_version":"1.0.0","stage":"AUTHENTICATION","outcome":"SUCCESS","reason_code":"authentication_succeeded","client_id":"client-a"}
{"event_schema_version":2,"timestamp":"2026-12-12T05:10:56.809+00:00","event_type":"rate_limit_decision","request_id":"6fc08fd9-3121-4ae7-8086-21e3f76ed94e","policy_version":"1.0.0","stage":"RATE_LIMIT","outcome":"ALLOWED","reason_code":"rate_limit_allowed","limit":3,"remaining":2,"window_seconds":10,"client_id":"client-a"}
{"event_schema_version":2,"timestamp":"2026-12-12T05:10:56.809+00:00","event_type":"security_decision","request_id":"6fc08fd9-3121-4ae7-8086-21e3f76ed94e","policy_version":"1.0.0","stage":"INPUT","action":"ALLOW","policy_ids":[],"reason_code":"input_allowed","client_id":"client-a"}
{"event_schema_version":2,"timestamp":"2026-12-12T05:10:56.809+00:00","event_type":"security_decision","request_id":"6fc08fd9-3121-4ae7-8086-21e3f76ed94e","policy_version":"1.0.0","stage":"OUTPUT","action":"ALLOW","policy_ids":[],"reason_code":"output_allowed","client_id":"client-a"}
{"event_schema_version":2,"timestamp":"2026-12-12T05:10:56.809+00:00","event_type":"request_completed","request_id":"6fc08fd9-3121-4ae7-8086-21e3f76ed94e","policy_version":"1.0.0","stage":"REQUEST","status_code":200,"duration_ms":0.461,"outcome":"SUCCESS","client_id":"client-a"}
{"event_schema_version":2,"timestamp":"2026-12-12T05:10:56.811+00:00","event_type":"authentication_decision","request_id":"b42f5687-df50-4147-9bc0-2ff0317c2e0d","policy_version":"1.0.0","stage":"AUTHENTICATION","outcome":"SUCCESS","reason_code":"authentication_succeeded","client_id":"client-a"}
{"event_schema_version":2,"timestamp":"2026-12-12T05:10:56.811+00:00","event_type":"rate_limit_decision","request_id":"b42f5687-df50-4147-9bc0-2ff0317c2e0d","policy_version":"1.0.0","stage":"RATE_LIMIT","outcome":"REJECTED","reason_code":"rate_limit_exceeded","limit":3,"remaining":0,"window_seconds":10,"retry_after_seconds":10,"client_id":"client-a"}
{"event_schema_version":2,"timestamp":"2026-12-12T05:10:56.811+00:00","event_type":"request_completed","request_id":"b42f5687-df50-4147-9bc0-2ff0317c2e0d","policy_version":"1.0.0","stage":"REQUEST","status_code":429,"duration_ms":0.101,"outcome":"RATE_LIMITED","client_id":"client-a"}
```

## Phase 2.5 · 以版本区分单引擎和混合引擎

native 保持 v2 格式、字段和顺序。hybrid 使用 event_schema_version=3。所有 v3 事件带 engine_mode=hybrid 和额外配置的 engine_config_version，policy_version 仍指原生 YAML。认证通过才有 client_id。请求 ID 是事件分组依据。

v3 的 INPUT 和 OUTPUT 分别可有两条记录，按 engine 区分 native、nemo。NeMo 的 duration_ms 为一次独立检查的耗时，完成事件的同名字段是请求总耗时。NeMo 拒绝编号为 NEMO_INPUT_REGEX 或 NEMO_OUTPUT_REGEX。组件异常写 security_check_failed，原因是 nemo_check_failed 或 nemo_check_timeout，完成结果 CHECK_UNAVAILABLE。保持故障与策略拒绝分开。401、429 和参数错误均无内容检查事件。

### 2026-12-12 回环 HTTP 实测节选

下表由 tests.live_nemo 提取。四次请求均为 client-a，首先认证成功并通过额度判断。最后一行单独注入检查异常。括号表示运行的引擎。

|request_id|按顺序执行的检查|完成结果|
|---|---|---|
|06bad003-4ff7-4cfc-95f0-078217e82236|输入和输出均为 ALLOW(native) → ALLOW(nemo)|200 SUCCESS|
|1c929d9d-d9b6-4f0f-8d03-da847f02d87f|输入 ALLOW(native) → BLOCK(nemo)|403 POLICY_BLOCKED|
|6e014f39-d7e8-4757-80df-2959e54a85f2|输入均 ALLOW，输出 ALLOW(native) → BLOCK(nemo)|403 POLICY_BLOCKED|
|9c30f0bd-a3aa-4afa-8655-f76e341e6758|输入 ALLOW(native) → nemo_check_failed|503 CHECK_UNAVAILABLE|

下面是浏览器实际匿名请求的完整 v3 事件。

```jsonl
{"event_schema_version":3,"timestamp":"2026-12-12T05:42:19.986+00:00","event_type":"authentication_decision","request_id":"09345676-d700-4530-99bf-227ff0a078b9","policy_version":"1.0.0","stage":"AUTHENTICATION","outcome":"REJECTED","reason_code":"authentication_rejected","engine_mode":"hybrid","engine_config_version":"1.0.0"}
{"event_schema_version":3,"timestamp":"2026-12-12T05:42:19.986+00:00","event_type":"request_completed","request_id":"09345676-d700-4530-99bf-227ff0a078b9","policy_version":"1.0.0","stage":"REQUEST","status_code":401,"duration_ms":0.285,"outcome":"UNAUTHENTICATED","engine_mode":"hybrid","engine_config_version":"1.0.0"}
```

禁止直接记录 SDK 对象、原始检查结果、配置内容、消息、身份材料及异常详情。以后可以按 engine、stage、action 和状态码等有限集合聚合。请求 ID、调用者 ID、密钥和摘要不作为指标标签。
