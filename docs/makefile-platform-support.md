# Make 入口逐项核验

A 平台，B Python，C 增强，D 引擎，E 当前镜像，F 服务，G 历史，H 回收，I 后续 CI 候选。除 help 均用 Python 3.12，Docker 管理入口要求本机 Desktop。依赖列 U 为 uv，D 为 Desktop，N 为本机增强环境，H 为历史资源。按完整操作保守列出，镜像内的 NeMo 单独封装。修改指写入文件、运行证据、缓存或改变服务，纯查询也可能生成工具缓存。实跑、子项、预演分别表示顶层执行、任务内调用、只检查入口。Linux 候选尚未单独验收，受限表示 Desktop 路径不开放。

|make|功能|依赖|修改|Mac|Linux|CI 建议|
|---|---|---|---|---|---|---|
|help|List tasks (default)|—|否|实跑|实跑|4.1|
|version|Show project and tool versions|U|否|实跑|实跑|4.1|
|doctor|Report Python and Docker prerequisites|UDNH|否|子项|受限|本机|
|doctor-python|Check the two Python environments|UN|否|实跑|实跑|4.1|
|doctor-docker|Check local Desktop, tools and images|UDH|否|预演|受限|本机|
|diagnose|Check environment and managed state|UDNH|否|预演|受限|本机|
|setup|Sync locked default environment|U|是|实跑|实跑|4.1|
|setup-nemo|Sync locked NeMo environment|UN|是|预演|候选|I 4.2|
|setup-all|Prepare both virtual environments|UN|是|实跑|实跑|4.1|
|lint|Run Ruff checks|—|是|实跑|子项|4.1|
|format-check|Check formatting|—|是|实跑|子项|4.1|
|format|Apply formatting to project Python files|—|是|预演|候选|本机|
|compile|Compile project modules|—|是|实跑|子项|4.1|
|check|Check lock, dependencies, Ruff, Python and shell|U|是|实跑|候选|I 4.2|
|test|Run default tests|—|是|实跑|子项|4.1|
|test-enhanced|Run enhanced tests and integrations|N|是|实跑|子项|4.1|
|test-nemo|Run real SDK tests|N|是|实跑|实跑|4.1|
|test-docker|Run historical offline Docker tests|—|是|实跑|候选|I 4.2|
|test-compose|Run offline Compose tests|—|是|实跑|候选|I 4.2|
|test-ops|Run offline operations tests|—|是|实跑|子项|4.1|
|test-all|Run default and enhanced suites|N|是|预演|候选|I 4.2|
|build|Validate and reuse the three historical images|DH|是|预演|受限|本机|
|build-native|Validate and reuse historical Native|DH|是|预演|受限|本机|
|build-hybrid|Validate and reuse historical Hybrid|DH|是|预演|受限|本机|
|build-evaluation|Validate and reuse historical Evaluation|DH|是|预演|受限|本机|
|dev-check|Build and test current HEAD under temporary tags|DN|是|预演|受限|本机|
|images|List project image identities and availability|D|否|预演|受限|本机|
|inspect|Probe all pinned images|DH|是|子项|受限|本机|
|inspect-native|Probe Native|DH|是|预演|受限|本机|
|inspect-hybrid|Probe Hybrid|DH|是|预演|受限|本机|
|inspect-evaluation|Probe Evaluation|DH|是|预演|受限|本机|
|smoke|Run infrastructure smoke checks|DH|是|子项|受限|本机|
|runtime-validate|Validate local runtime policy|—|是|子项|候选|I 4.2|
|runtime-inspect|Inspect hardened runtimes|DNH|是|预演|受限|本机|
|runtime-test|Test all hardened profiles|DNH|是|子项|受限|本机|
|runtime-test-native|Test hardened Native|DH|是|预演|受限|本机|
|runtime-test-hybrid|Test hardened Hybrid|DNH|是|预演|受限|本机|
|runtime-test-evaluation|Test hardened Evaluation|DNH|是|预演|受限|本机|
|compose-validate|Check Compose configuration and profiles|D|是|预演|受限|本机|
|up|Start Native|DH|是|预演|受限|本机|
|up-native|Start Native|DH|是|预演|受限|本机|
|up-hybrid|Start Hybrid|DH|是|预演|受限|本机|
|up-dual|Start both gateways|DH|是|预演|受限|本机|
|status|Show managed service states and endpoints|D|否|预演|受限|本机|
|ports|Show current loopback API URLs|D|否|预演|受限|本机|
|health|Check HTTP and Docker health|D|否|预演|受限|本机|
|logs|Show only sanitized event summaries (TAIL=1..200)|D|否|预演|受限|本机|
|stats|Sample service CPU, memory, PIDs and IO|D|否|预演|受限|本机|
|restart|Restart managed gateways|D|是|预演|受限|本机|
|recreate|Replace managed gateways and rotate synthetic identities|D|是|预演|受限|本机|
|down|Remove the managed manual project|D|是|预演|受限|本机|
|evaluate|Run offline paired evaluation and export|DH|是|预演|受限|本机|
|reproduce|Compare archived paired results|—|是|子项|子项|4.1|
|integration|Run two rounds of dual gateway HTTP contracts|DNH|是|预演|受限|本机|
|benchmark|Measure three local topologies|DH|是|预演|受限|本机|
|verify-fast|Run quality and operations tests without Docker|U|是|实跑|实跑|4.1|
|verify-python|Check both environments and all Python tests|UN|是|实跑|实跑|4.1|
|verify-docker|Run real infrastructure and hardened checks|DNH|是|预演|受限|本机|
|verify-compose|Run the full ten-project Compose suite|DNH|是|子项|受限|本机|
|verify|Run full acceptance with a JSON report|UDNH|是|预演|受限|本机|
|clean-dry-run|Preview disposable Python cache files|—|否|预演|候选|本机|
|clean|Remove only eligible local Python bytecode|—|是|预演|候选|本机|
|doctor-current|Validate current release against HEAD and the Engine|D|否|实跑|受限|本机|
|doctor-historical|Check pinned historical prerequisites|UDNH|否|预演|受限|本机|
|build-current|Build or reuse a verified three-image set for this checkout|D|是|实跑|受限|本机|
|up-current-native|Start local current Native and show the mapped port|D|是|预演|受限|本机|
|up-current-hybrid|Start local current Hybrid and show the mapped port|D|是|预演|受限|本机|
|up-current-dual|Start both current gateways|D|是|预演|受限|本机|
|integration-current|Run paired current Dual HTTP contracts|DN|是|预演|受限|本机|
|evaluate-current|Reproduce current offline reports in a temporary volume|D|是|预演|受限|本机|
|verify-current|Verify Python and current images, runtimes and Compose|UDN|是|实跑|受限|本机|
|verify-historical|Explicit alias for pinned acceptance with preflight|UDNH|是|实跑|受限|本机|
|verify-reproducibility|Independently rebuild and compare current images|DN|是|预演|受限|本机|
|verify-final|Verify current acceptance and independent rebuilds|UDN|是|实跑|受限|本机|
|clean-current|Release only this checkout's current image tags|D|是|预演|受限|本机|
|platform|Report host, runner hints and local Docker observations|—|否|实跑|实跑|4.1|
|capabilities|Inspect development tools and optional capabilities|—|否|实跑|实跑|4.1|
|doctor-platform|Require a recognized platform and bootstrap tools|U|否|实跑|实跑|4.1|
|doctor-ci|Require the default locked Python environment without Docker|U|否|实跑|实跑|4.1|
|test-platform|Run offline platform and workflow contracts|—|是|实跑|子项|4.1|
|verify-platform|Check CI prerequisites and platform contracts|U|是|实跑|实跑|4.1|

## 4.2 新增目标

上表固定于 4.1 的 81 个目标。当前共 87 个。以下均需 Python 3.12，均无需 Docker 或历史镜像，可能写入本机缓存。ci- 系列另生成本地报告。远端调用见[作业图](python-ci-architecture.md)。

|目标|用途|环境|验证范围|
|---|---|---|---|
|ci-fast|快速预检、质量与工程测试|默认、uv|Mac、Ubuntu|
|ci-default|独立默认测试|默认、uv|Ubuntu，Mac Full 覆盖内部步骤|
|ci-enhanced|增强测试和评测|双环境、uv|Ubuntu，Mac Full 覆盖内部步骤|
|ci-evaluation|历史及新评测|双环境、uv|Mac，Ubuntu 增强子项|
|ci-full|顺序完整计划|双环境、uv|Mac，Ubuntu 分作业执行|
|test-ci|工作流契约|默认|Mac，Ubuntu 快速子项|

## 4.3 镜像 CI

新增四个目标，共 91 个帮助入口。先 make setup。test-docker-ci 仅需默认环境。ci-docker-preflight 读取当前本地引擎和源码。ci-docker-build 单轮，ci-docker-repro 双轮，两者都需要可用的索引和依赖来源，临时标签随用随清，允许本机共享缓存。支持范围及参数见[平台表](docker-image-build-ci.md)。

## 4.4 容器集成

新增三个入口，合计 94 个。test-container-ci 在默认环境执行离线测试。ci-container-preflight 与 ci-container-integration 需要 make setup-all、.venv-nemo、干净提交和本地引擎。支持 Mac Desktop ARM64 与 Ubuntu 原生 AMD64。旧受管操作保留原平台限制。详见[启动说明](docker-container-integration-ci.md)。

## 4.5 行为

共 98 个目标。Mac ARM64 和 Ubuntu x64 均可在默认环境执行 make test-ci-evidence、ci-cache-plan、ci-evidence-pack 和 ci-evidence-verify。托管缓存读写限定 Linux x64 事件。 见[作业图与复验](ci-artifacts-and-evidence.md)和[缓存策略](ci-cache-strategy.md)。

## 4.6 八个新增命令

Python 3.12 与 uv 支持 version-check、release-plan、rollback-plan、test-delivery 和 delivery-verify。预览要求干净检出，NEXT_VERSION 可选。离线核验显式指定 DELIVERY_FILE 与 DELIVERY_SHA256。delivery-preflight、delivery-rehearsal 和 rollback-rehearsal 依赖完整双环境与本地引擎，支持 Desktop ARM64 和原生 Linux AMD64。后两条共用整套演练，执行一条即可。

## 4.7 综合复核

test-acceptance 使用默认环境 pytest。ci-history、ci-acceptance 使用项目 Python 3.12 标准库，不启动引擎。后者需要两个直接 ZIP 路径及四个摘要，详见[变量表](ci-cd-acceptance.md)。
