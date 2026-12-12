# 从一次请求理解网关

早期练习保留对应阶段语境，供项目完成后复盘。当前启动需先按[认证手册](authentication.md)配置，旧的匿名聊天示例将得到 401。可从 [README](../README.md) 的隔离实例开始。

## Phase 0 · 先确认运行的是哪个 Python

系统的 `python3` 和项目里的 `.venv/bin/python` 可以指向不同版本。虚拟环境让项目使用独立的依赖目录。这里直接写解释器路径，换一个终端也能确定用的是哪一份。首次执行 `uv sync` 时，uv 读取 `pyproject.toml` 的版本约束和 `uv.lock` 的精确解。加 `--locked` 可以防止不知情地改锁，`--no-build` 要求使用预构建包。

```bash
uname -m
python3 --version
python3.12 --version
.venv/bin/python -c 'import platform, sys; print(sys.executable, platform.machine())'
git status --short --branch
```

**练习**。对比两条版本命令，确认项目解释器路径包含 `.venv`、架构为 arm64。再用 `git check-ignore -v .venv/bin/python .env` 找出排除规则，解释为什么版本库应保留锁文件、排除虚拟环境与密钥文件。

## Phase 1 · 跟着“你好”走一遍

1. [README 启动命令](../README.md)中的 `app.main:app` 表示从 `app/main.py` 导入名为 `app` 的对象。Uvicorn 监听回环地址，把 HTTP 请求交给 ASGI 应用。端口用于区分同一台机器的服务。
2. [app/schemas.py](../app/schemas.py) 把 JSON 转成 ChatRequest 和 Message。缺字段、空白文本、错误角色会在调用模型前被拒绝。字段校验只关心形状与边界。判断内容能否发送给模型需要后续的策略层。
3. [app/factory.py](../app/factory.py) 的 `create_app` 默认装配 Mock，也允许测试替换后端。chat 拿到已验证消息后等待模型，最终封装 ID、时间、模型名和一条回复。异常处理器只给出说明，避免把校验器保存的原始输入放回错误体。
4. [app/adapters.py](../app/adapters.py) 的 Protocol 写出约定。适配器实现异步 `complete(messages)` 并交回字符串。Mock 对最后一条消息返回 `Mock: 你好`。每次调用有 2 秒预算，只有明确可重试的错误允许第二次调用。超时直接报 504。普通失败报 502。
5. [tests/test_adapters.py](../tests/test_adapters.py) 直接调用 Python 对象，验证回复、取消和调用次数。[tests/test_api.py](../tests/test_api.py) 通过 HTTPX 将请求在进程内送入 FastAPI，验证序列化、状态码和异常处理。[tests/conftest.py](../tests/conftest.py) 指定 asyncio 执行测试并捕获 DEBUG 及以上级别日志。只有单独启动服务再 curl，才能发现端口占用等进程外问题。

### 手动练习

- 按 README 启动，连续发送两次相同请求。找到两次都相同的回复和每次变化的 ID。时间戳只有秒精度，可能相同。
- 把最后一条角色改为 `assistant`，观察 422。改回 `user`、把文本改成空格，再对比错误说明。用 `.venv/bin/python -m pytest -q -k invalid` 运行相关用例。
- 用 `.venv/bin/python -m pytest -v tests/test_adapters.py` 找出请求最多尝试几次。思考如果后端已经处理请求，盲目重试可能造成哪些额外费用。

### 常见问题

|现象|先检查|处理|
|---|---|---|
|找不到 fastapi 或版本不符|当前目录和解释器路径|回到项目根目录，按 README 同步，使用 `.venv/bin/python`。|
|uv 无法写入缓存|是否可写项目目录|使用 `--cache-dir .uv-cache`。仅在本机已有完整缓存时追加 `--offline`。|
|PyPI 域名解析失败|网络与执行环境的网络授权|使用获准访问 PyPI 的环境，保留 TLS 和哈希校验。|
|Address already in use|端口已被占用|把服务和 curl 的端口一起改为 8001。|
|Operation not permitted 或 curl 连接失败|运行环境是否允许回环监听和访问，服务终端是否仍在运行|在允许本地联网的终端启动并请求同一地址，保留 127.0.0.1。|
|400 或 422|JSON 引号、Content-Type、最后一条消息|先复制 README 示例，再一次改一个字段。|

## Phase 2.1 · 模型到底收到了什么

假设最后一条消息是「联系 demo@example.com」。Pydantic 先判断字段是否合法。输入检查器将邮箱换为 `[EMAIL]`，模型收到「联系 [EMAIL]」。只看 Mock 的回复无法证明历史消息也被处理。为此，[API 测试](../tests/test_api.py)用 AsyncMock 记录模型每次调用的参数，核对所有角色与重试数据。拒绝时则断言一次都没调用。

### 从代码理解 Python

|概念|在本项目里找什么|
|---|---|
|模块与包|一个可导入的 Python 文件是一个模块。`app/security/` 是放置相关模块的包。`__init__.py` 标记常规包，这里也用它说明目录用途。|
|Enum|枚举把可选值集中到一个类型。[Action](../app/security/policies.py) 用 StrEnum 定义三种字符串动作，避免在各处手写动作名。|
|dataclass|自动生成构造、比较等方法。[GuardResult](../app/security/input_guard.py) 用它携带结果。frozen 限制字段重新赋值，内部 Message 仍可变，所以创建独立副本。|
|BaseModel|[Message](../app/schemas.py) 继承 Pydantic BaseModel，运行时检查角色、文本长度等约束。|
|类型注解|`Sequence[Message]` 提示函数接受有顺序的消息集合，`-> GuardResult` 描述返回类型。注解本身通常不执行运行时校验。|
|正则表达式|用模式描述一类文本。例如 `[0-9]{5}` 匹配五位数字。`subn` 同时给出替换后文本与替换次数。|
|高内聚与低耦合|规则定义放一起，检查器只负责判断和生成新消息。HTTP 状态码由路由决定，替换模型无需改规则。|

### 从输入到输出

输入防护（Input Guardrails）决定内容能否进入模型。识别是找出符合指定格式的片段，脱敏是将片段换成占位符。安全策略把条件映射到动作。普通文本 ALLOW，匹配演示字段 MASK，命中拒绝标记 BLOCK。只要任意一条消息需要拒绝，就不应发送其他消息。

输出防护（Output Guardrails）会检查模型自己生成的回复。仅检查输入无法覆盖模型新生成的内容，输出检查留待 Phase 2.2。固定模式容易复现，也可能误报正常文本或漏掉未覆盖格式，见[示例](security.md)。以后评估 NeMo 时要在相同输入、相同后端下比较覆盖范围、误报、延迟和失败行为，再决定是否接入。

### 跟着这一次分支开发学习 Git

分支是指向某个提交的可移动名称。`main` 是默认分支，`HEAD` 通常指向当前分支。`origin` 是本地为 GitHub 仓库保存的简称。`origin/main` 是本地上一次得知的远程位置，可能过时。开始时两个分支共享 `67816bb`，新提交只推进当前功能分支。下面记录本次流程，无需重复创建分支或推送。

|命令|为什么用、状态如何变化|本地影响 / GitHub 影响|常见问题|
|---|---|---|---|
|`git status`|查看当前分支及已暂存、未暂存、未跟踪文件|只读查看 / 无|若有意外修改，先确认归属|
|`git branch -vv`|查看星号所在分支及跟踪关系|只读查看 / 无|没有上游时先确认远端|
|`git remote -v`|检查拉取和推送地址是否属于指定仓库|只读查看 / 无|地址错误时暂停推送|
|`git log --oneline -5`|找出当前起点和最近提交|只读查看 / 无|看不到预期提交时检查分支|
|`git ls-remote --heads origin`|向 GitHub 查询实时分支编号|无文件改动 / 只读|私有仓库访问失败时核对账号|
|`git switch -c feat/input-security`|新建分支并移动 HEAD，起点相同时内容不变|改本地分支，切换时可能更新文件 / 无|同名分支已存在时先检查，不覆盖|
|`git diff`、`git diff --cached`|依次比较工作区与暂存区、暂存区与上次提交|只读查看 / 无|未跟踪文件通常不会显示，结合 status|
|`git add -- app/main.py`|示范将指定文件的当前版本放入暂存区|改本地索引 / 无|之后又编辑的内容需重新检查和暂存|
|`git commit -m "…"`|把暂存区保存为新提交，当前分支前移|改本地历史 / 无|无可提交内容时看暂存差异|
|`git push -u origin feat/input-security`|上传提交并建立跟踪关系|改跟踪配置 / 创建或更新远程功能分支|远端有新提交时先比较历史，不强推|

Pull Request（PR）让仓库所有者比较来源分支和目标分支。Code Review 是核对变更是否满足需求、测试是否有效、是否有遗漏。创建 PR 会新增远程审查记录，主分支内容保持原状。Merge 会把改动合入目标分支。两边同时修改同一段代码而 Git 无法自动协调时会出现合并冲突，需要理解两边意图、整理结果并重新测试。本阶段只审查，不执行合并。

### 五个手动练习

前三项共用一次启动。先在项目根目录按 [README](../README.md) 同步依赖，运行以下命令。在浏览器打开 [Swagger UI](http://127.0.0.1:8000/docs)，展开绿色 POST，点击 **Try it out**，每次完整替换请求体，点 **Execute** 查看 **Server response**。完成后在服务终端按 Ctrl+C。

```bash
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

**1 · 正常放行**

```json
{"messages":[{"role":"user","content":"请介绍一下Docker"}]}
```

预期 200，回复为 `Mock: 请介绍一下Docker`。体会 ALLOW 会保留正常文本。如果出现 422，检查 JSON 和最后一条角色。

**2 · 模拟邮箱脱敏**

```json
{"messages":[{"role":"user","content":"联系 demo@example.com"}]}
```

预期 200，回复为 `Mock: 联系 [EMAIL]`。输入框保留原文，模型只收到替换值。若响应仍回显邮箱，确认分支、域名和运行中的服务版本。

**3 · 拒绝优先**

```json
{"messages":[{"role":"user","content":"demo@example.com [DEMO_BLOCK]"}]}
```

预期 403 和 `input_policy_blocked`。理解拒绝优先于脱敏。若返回 200，检查方括号、大小写以及端口。

**4 · 复跑质量检查**

```bash
.venv/bin/python -m pytest -v -W error
.venv/bin/ruff check app tests
.venv/bin/ruff format --check app tests
```

本次应看到 44 项通过、静态检查通过和 11 个文件格式符合要求。pytest 验证行为，Ruff 检查代码与格式。找不到解释器时先确认当前目录并按 README 同步。

**5 · 审查这次 PR**

打开[私有仓库的 PR 列表](https://github.com/Zykis1024/SecureLLM-Infra-Lab/pulls)，选择来源为 `feat/input-security`、目标为 `main` 的开放 PR。查看 **Commits**，再在 **Files changed** 找到 `app/main.py` 与 `tests/test_api.py`。对照以下命令。

```bash
git log --oneline main..feat/input-security
git diff main...feat/input-security -- app/main.py tests/test_api.py
```

预期看到检查发生在模型调用前，拒绝或异常分支提前返回，补试只用处理后的内容。检查对应测试是否验证实际调用参数。页面显示 404 时确认登录账号和私有仓库权限。练习到审查为止，保留 PR 开放。

## Phase 2.2 · 追踪一条模型新生成的邮箱

输入侧（Input Guardrails）检查将要发送给模型的消息，输出侧（Output Guardrails）检查模型实际生成的文字。两个检查点一起构成双向处理链路。以「请返回一条模拟客户信息」为例，输入没有地址，模型仍可能在回答中新增地址。只有最后的回复里出现占位符，才能看到输出处理的效果。如果只用 Mock 回显，邮箱可能在第一步就被替换，无法单独证明输出检查生效。

### 怎样让测试能证明每一步

|工具或概念|在本次实现中的作用|
|---|---|
|测试替身与依赖注入|用可控对象替代实际后端。调用 `create_app(adapter)` 时从外面传入对象，无需改默认模型或加调试路由。|
|Stub、Mock、Fake|Stub 给出约定回复，如 [固定回复模型](../tests/fixed_replies.py)。Mock 记录调用，便于验证参数和次数。Fake 用简化实现模拟某个服务，例如本项目的回显后端。|
|AsyncMock|设置异步返回值或一连串结果，如先抛出暂时错误、再成功。通过 await 记录检查两次输入是否都已脱敏。|
|pytest fixture|按用例准备模型、HTTP 客户端和检查器观察对象，避免各测试共享状态。|
|monkeypatch|在测试范围内临时替换路由实际调用的检查函数，可观察次数或模拟异常，结束后自动恢复。|
|caplog|捕获测试范围的日志，检查是否包含合成邮箱、拒绝原文或异常详情。|

[输出单测](../tests/test_output_guard.py)直接断言文本、动作和编号。[联合测试](../tests/test_security_pipeline.py)让请求经过路由、输入检查、模型与输出检查。回归测试保留旧的 44 项用例，以发现共享代码改动造成的行为变化。

共享规则可以让两端按同一约定替换字段，路由只处理 HTTP 映射。模型生成允许有限补试，输出检查只看最终一次成功回复。检查器故障时停止返回文本称为 Fail Closed。即使检查器抛出与模型相同的暂时错误，也只返回检查失败，避免重复生成。

### 分支依赖

堆叠式 PR（Stacked Pull Requests）把第二项改动放在第一项的功能分支上。此次 `feat/output-security` 从 `feat/input-security` 创建，比较这两个分支即可只看到输出检查的改动。PR #1 合并后需要核对后续 PR 的目标是否已切到 main，并复核差异和测试，避免重复纳入早期变更。

## Phase 2.3 · 通过一次脱敏请求读懂策略与审计

先看[实测三行事件](audit-logging.md)，再按以下顺序阅读。例子中 INPUT 是 MASK，OUTPUT 是 ALLOW。回显模型拿到的邮箱已变成占位符，输出阶段自然找不到原邮箱。要看模型自己生成数据的路径，读 `tests/live_audit.py` 中的 masked 场景。

1. **YAML 与 Schema**。YAML 用缩进和键值表达层次。Schema 规定哪些键必须出现、值是什么类型。`policy_loader.py` 在键被合并成字典前拦下重复项。`policy_config.py` 用 Pydantic 拒绝缺失项和不支持的动作。结构版本改变意味着读取程序需要理解新格式，策略版本描述本次采用的业务决定。
2. **规则和策略**。注册表像一份可选清单。`policies.py` 定义能识别什么，配置声明命中后做什么。应用工厂把配置编成一份固定的规则集合，称为快照。两个阶段共享这一版本。BLOCK 具有最高优先级，先拒绝，再决定是否替换。Fail Closed 表示安全条件无法确认时停止处理，例如无效配置不启动、检查异常不转发内容。
3. **请求追踪**。HTTP Header 传递正文之外的元数据。ASGI 规定服务器怎样通过 scope、receive、send 与异步应用交互。中间件包住路由处理，可在校验前分配 ID，在响应头发出时写入 ID。`request_context.py` 为每个请求单独复制 state，避免交错执行的协程读到同一全局变量。另一种方案 ContextVar 让值随执行上下文传递，使用时需要考虑子任务继承和恢复。当前实现显式传递状态。
4. **事件与故障**。`audit.py` 输出 JSON Lines，一行一个 JSON 对象。同一请求的行通过 request_id 关联。结构化字段方便程序筛选。审计关注谁作出了哪种决定，v1 只记录阶段与规则，v2 引入认证身份。当前模型调用和两次检查的顺序见 `factory.py`。`tests/test_audit.py` 用并发屏障、模拟异常和真实序列化结果验证关键约束。
5. **日志、指标、追踪**。日志可以还原单次请求的决定。指标适合统计某阶段单位时间内的拒绝数。链路追踪描述多个服务调用之间的因果关系。请求 ID 每次不同，用作指标标签会产生大量时间序列。未来可以用 Prometheus 聚合低基数指标、Grafana 展示趋势，再按请求 ID 查日志。

### 面试与复盘

|问题|回答要点|
|---|---|
|为何抽离策略？|调整某阶段动作只需改配置和重启。匹配能力仍受代码审查约束。|
|怎样避免错配置上线？|限长读取，拒绝重复键，校验类型、规则集合和动作，失败时不提供该实例。|
|如何保证版本一致？|请求对同一工厂闭包中的快照执行两次检查，事件使用同一版本。|
|如何处理多命中？|先按注册顺序取首条拒绝规则，无拒绝才依次替换，ID 去重。|
|如何追踪失败请求？|读响应头 X-Request-ID 查审计流。聊天结果 ID 仅在成功响应中产生。|
|为什么不记录脱敏后的完整消息？|规则可能没有覆盖全部敏感格式，保留正文仍有风险。|
|并发如何避免串联？|每请求独立状态，用 UUID 分组检查事件数量、顺序和动作。|
|检查器失败怎样处理？|返回 503，输入失败不访问模型，输出失败丢弃回复。|
|审计失败怎样处理？|维持原安全判断，发出最小告警，接受本地实验事件缺失的代价。|
|为什么不做热更新？|启动时加载避免每请求读盘，还省去切换原子性、失败回滚与版本漂移的管理。|
|未来多个 Pod 如何保持一致？|分发同一受审配置，滚动更新时核验各实例版本，保留回滚路径。当前未部署。|
|为什么指标不用请求 ID？|每个 ID 都产生新标签组合，存储和查询成本会随请求数增长。|

## Phase 2.4 · 一次请求怎样获得准入

### 凭据、身份、请求

API 是程序间约定的调用方式。HTTP Header 携带随请求传递的元数据，Authorization 是放认证信息的字段，Bearer 表示谁持有相应秘密值，谁就能按这个身份调用。API Key 是给程序使用的秘密值，适合用安全随机数生成。人使用的密码常较短、容易猜测，要另选密码存储方案。Authentication 确认身份，Authorization 决定权限。

client_id 类似账户名，API Key 用于证明身份，request_id 用于查一次调用。前两个请求可以来自同一账户，每个请求仍有独立编号。认证失败时尽早返回，省掉正文解析和模型计算。

安全随机数很难根据已观察的值预测下一个值。摘要把输入映射为固定长度的校验结果，同样的输入给出同样的摘要。校验材料可以验证猜测，也应保密。打印或提交密钥会产生难以收回的副本。环境变量让部署配置脱离代码，但也可能传给子进程。`.env` 留在本机，`.env.example` 只示范格式，本项目不会自动将文件导入环境。

### 窗口和并发

额度是一定时长内可以准入的次数。滑动窗口始终回看最近 W 秒。双端队列 deque 可以在右端写入新时间，在左端移除过期时间，无需每次移动整张表。单调时钟测经过的时间，避免系统校时改变窗口。测试用能手动前进的函数替代实际时钟，瞬间比较到期前、恰好到期和到期后。429 表示额度已用完，Retry-After 告知建议等待秒数。

进程拥有独立地址空间，线程是进程中可执行工作的单元，协程可以在等待时主动让出执行权。asyncio 的事件循环负责接着运行已就绪的任务。多个请求的处理时间可以重叠，这就是并发。若两个请求都读到最后一个位置，再各写一次，结果会超额，这叫竞争条件。用锁使检查和写入对其他任务表现为一个不可分割的操作，叫原子性。锁内不等待生成，避免慢请求拖住所有调用者。

### 与推理服务的关系

吞吐量指每秒完成多少工作，并发数表示同一时刻有多少工作在进行。请求频率限制可以减轻到达高峰，但准入后仍需调度器决定何时执行、能否合批以及显存够不够。参数错误也占用解析资源，所以按准入记账。模型内部补试属于同一次外部调用。需要控制真实算力时还应考虑 Token、上下文长度和同时运行的任务。多副本各自拥有内存，单机锁不能协调其他 Pod。

### 代码阅读与验证

按[配置](../app/access/config.py)、[认证](../app/access/authentication.py)、[限流](../app/access/rate_limiter.py)、[中间件](../app/observability/request_context.py)、[工厂](../app/factory.py)、[审计](../app/observability/audit.py)阅读。沿用 Phase 2.3 的逐请求对象，v2 增加身份和额度事件。

|路径|从 ChatContext.__call__ 开始追踪|
|---|---|
|成功|RequestAudit → _admit → Authenticator.authenticate → SlidingWindow.admit → 请求校验 → chat → check_input → complete_with_timeout → adapter.complete → check_output → ChatResponse → correlated_send → completed|
|认证失败|_admit → authenticate → authentication → 401 → correlated_send → completed，不读取正文|
|额度耗尽|_admit → authenticate → admit → admission → 429 → correlated_send → completed，无模型调用|
|模型补试|成功路径到 complete_with_timeout → 第一次 complete 暂时失败 → 第二次 complete 成功 → check_output 一次 → 响应和完成事件，只有一次 admit|

[认证测试](../tests/test_auth_config.py)用独立进程检查错误配置。[时间测试](../tests/test_rate_limiter.py)用可注入时钟验证到期和异常恢复。[审计测试](../tests/test_audit.py)验证取消传播与后续准入。[链路测试](../tests/test_access_pipeline.py)记录模型实际等待次数，并在并发屏障后按身份核对事件。[真实服务](../tests/live_access.py)通过 TCP 核对身份、额度和日志。具体结果见[验收报告](phase-2.4-report.md)。

### 22 个复盘问题与参考答案

1. **为什么网关需要 API Key？** 先建立可验证的调用者，才能限制其资源和关联操作。
2. **认证与授权有什么区别？** 前者识别调用者，后者决定该身份可访问的能力。
3. **为什么不把 Key 写进代码？** 克隆、历史提交和构建副本会扩大暴露范围，删除当前行不能清除历史。
4. **为什么选 Bearer？** 方便已有客户端用标准请求头传值，持有者可用，传输和保管同样重要。
5. **怎样避免配置错误变成匿名访问？** 在创建服务时拒绝缺失、重复、空白或无效的配置，不设置匿名回退。
6. **为什么按 client_id 计数？** 它由注册表确定，可跨请求保持稳定，无需用秘密值当索引。
7. **为什么选滑动窗口？** 它对最近 W 秒的准入数给出精确上限。
8. **固定窗口有何差别？** 整段归零，分段边界两侧可能出现两批紧邻的流量。
9. **为什么选单调时间？** 额度衡量间隔，系统墙钟被调整时仍需正确计算。
10. **并发怎样保证正确？** 在同一临界区清过期、查容量、写入时间，测试同时争用最后的位置。
11. **为什么生成过程不加这把锁？** 等待生成会把无关请求也串行化。
12. **如何隔离额度？** 每个已认证 ID 对应自己的队列，每个请求又有独立状态。
13. **内部补试为何不重复扣？** 外部只申请了一次准入，补试由生成层管理。
14. **401、403、429、503 如何区分？** 依次对应身份无效、内容拒绝、额度耗尽和检查组件不可用。
15. **Retry-After 怎么算？** 队首到期时间减当前时间，向上取整，最少一秒。
16. **怎样保护日志？** 仅构造白名单字段，测试检查输出流、响应与异常路径，避免记录整份请求。
17. **如何追踪一次请求？** 取 X-Request-ID 查找同组事件，在认证成功后用 client_id 对照调用者。
18. **限流服务故障怎么办？** 停止处理，返回固定 503，尽力写入故障和完成事件。
19. **单进程有什么局限？** 重启清空，进程之间不共享状态，单锁也只保护自己的事件循环。
20. **四个 Pod 如何共享额度？** 集中判定或共享原子存储，统一时钟，验证多副本竞争、超时和恢复。
21. **请求数与 Token 限额有什么差别？** 前者按次，后者按输入或生成的文本单位计量，长请求的成本不同。
22. **离生产还有多远？** 仍需密钥托管和撤销、权限管理、传输保护、分布式额度、持久审计、真实推理与容量评估。
