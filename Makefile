# GNU Make 3.81+. Only literal targets reach the dispatcher.
SHELL := /bin/sh
.NOTPARALLEL:
override TAIL := $(value TAIL)
export TAIL

help: ## List tasks (default)
	@awk '/^#@ / { print "\n" substr($$0,4) } /^[a-z][a-z-]*: ## / { split($$0,a,": ## "); printf "  %-27s %s\n",a[1],a[2] }' Makefile

override tasks := version doctor doctor-python doctor-docker diagnose \
  setup setup-nemo setup-all lint format-check \
  format compile check test test-enhanced \
  test-nemo test-docker test-compose test-ops test-all \
  build build-native build-hybrid build-evaluation dev-check \
  images inspect inspect-native inspect-hybrid inspect-evaluation \
  smoke runtime-validate runtime-inspect runtime-test runtime-test-native \
  runtime-test-hybrid runtime-test-evaluation compose-validate up up-native \
  up-hybrid up-dual status ports health \
  logs stats restart recreate down \
  evaluate reproduce integration benchmark verify-fast \
  verify-python verify-docker verify-compose verify clean-dry-run \
  clean
override tasks += doctor-current doctor-historical build-current up-current-native up-current-hybrid up-current-dual integration-current evaluate-current verify-current verify-historical verify-reproducibility verify-final clean-current
override tasks += platform capabilities doctor-platform doctor-ci verify-platform test-platform
override tasks += ci-fast ci-default ci-enhanced ci-evaluation ci-full test-ci
override tasks += test-docker-ci ci-docker-preflight ci-docker-build ci-docker-repro
override tasks += test-container-ci ci-container-preflight ci-container-integration
override tasks += test-ci-evidence ci-cache-plan ci-evidence-pack ci-evidence-verify
override tasks += test-delivery version-check release-plan delivery-preflight delivery-rehearsal delivery-verify rollback-plan rollback-rehearsal
override tasks += test-acceptance ci-history ci-acceptance
override tasks += kube-prepare kube-doctor kube-verify test-kube
override tasks += kube-render kube-up kube-tune kube-status kube-smoke kube-down kube-rehearse test-workloads
override tasks += kube-reliability test-reliability
override tasks += kube-platform-prepare kube-platform-verify test-kube-platform
override tasks += obs-prepare obs-up obs-status obs-bench obs-verify obs-down test-observability
override tasks += test-deepseek deepseek-key deepseek-serve deepseek-live deepseek-verify
.PHONY: help $(tasks)
$(tasks):
	@exec /bin/bash scripts/ops/run.sh "$@"


#@ DeepSeek / 模型接入
deepseek-serve: ## 启动本机 Flash 网关，仅显式模型请求产生费用
deepseek-key: ## 仅在本机终端交互式保存密钥，不发起请求
test-deepseek: ## 离线测试 DeepSeek 接口、流式响应、预算和可靠性
deepseek-verify: ## 在临时 Docker 和 kind 环境中进行无付费验收
deepseek-live: ## 显式付费验收，仅提交两次固定 Flash 合成问答

#@ Observability / 可观测性与性能
obs-prepare: ## 准备固定摘要的监控组件
obs-up: ## 创建或检查独立双网关监控环境
obs-status: ## 核对采集目标、数据源与面板
obs-bench: ## 执行限量并发实验并保存逐请求观测
obs-verify: ## 独立构建、测量、验收并回收临时环境
obs-down: ## 回收当前工作区的监控环境
test-observability: ## 离线验证指标、告警与性能证据

#@ Kubernetes integration / 资源管理、路由与应用交付
kube-platform-prepare: ## 准备固定版本的 Helm 与集群组件
kube-platform-verify: ## 一次建群验收配额、HPA、路由、Helm 与恢复
test-kube-platform: ## 离线检查集群交付与扩缩容契约

#@ Kubernetes reliability / 滚动更新与回滚
kube-reliability: ## 独立集群验证双副本发布、回滚与持续流量
test-reliability: ## 离线验证发布与流量测量契约

#@ Kubernetes development / 双模式开发集群
kube-render: ## 校验开发与调优配置及资源引用
kube-up: ## 创建或更新本地双网关，应用开发配置
kube-tune: ## 调整 Native 配置并验证两种模式
kube-status: ## 查看项目集群和部署的就绪状态
kube-smoke: ## 从独立 Pod 访问两条业务路径
kube-down: ## 仅销毁本项目拥有的开发集群
kube-rehearse: ## 在独立临时集群验收双模式、配置回退和恢复
test-workloads: ## 运行部署与配置离线契约测试

#@ Local Kubernetes / 本地 Kubernetes
kube-prepare: ## 下载并校验项目内 kind 和固定 ARM64 节点镜像
kube-doctor: ## 核对本地引擎、工具版本与节点镜像
kube-verify: ## 在临时集群验证当前 Native 网关并清理
test-kube: ## 离线验证 Kubernetes 契约

#@ Final acceptance / 综合验收
test-acceptance: ## 离线测试联合验收与质量门
ci-history: ## 离线复核 4.1 至 4.6 历史证据
ci-acceptance: ## 比对 CI_ZIP 和 DELIVERY_ZIP 及四个外部摘要

#@ Versioned delivery / 隔离交付
version-check: ## 核验版本、锁和应用声明
release-plan: ## 预览 NEXT_VERSION 和受限目标，不发布
delivery-preflight: ## 检查引擎与演练资源
test-delivery: ## 离线测试版本和交付策略
delivery-rehearsal: ## 在临时回环仓库完成双版本交付与回退
delivery-verify: ## 离线核验 DELIVERY_FILE 和 DELIVERY_SHA256
rollback-plan: ## 预览演练回退范围
rollback-rehearsal: ## 运行完整演练及故障恢复

#@ CI evidence
test-ci-evidence: ## Test cache and evidence contracts offline
ci-cache-plan: ## Show current cache scope and exact keys
ci-evidence-pack: ## Package explicit EVIDENCE_INPUT into EVIDENCE_OUTPUT
ci-evidence-verify: ## Check EVIDENCE_BUNDLE against EVIDENCE_SHA256

#@ Container CI
test-container-ci: ## Test integration contracts offline
ci-container-preflight: ## Check local engine, Compose and enhanced interpreter
ci-container-integration: ## Rebuild twice, exercise live Compose services and clean up

#@ Image CI
test-docker-ci: ## Run offline image CI contracts
ci-docker-preflight: ## Check local engine, builder and source
ci-docker-build: ## Build, inspect and clean three local images
ci-docker-repro: ## Repeat all builds and compare verified snapshots

#@ General
version: ## Show project and tool versions
doctor: ## Report Python and Docker prerequisites
doctor-python: ## Check the two Python environments
doctor-docker: ## Check local Desktop, tools and images
diagnose: ## Check environment and managed state

#@ Environment
setup: ## Sync locked default environment
setup-nemo: ## Sync locked NeMo environment
setup-all: ## Prepare both virtual environments

#@ Quality
lint: ## Run Ruff checks
format-check: ## Check formatting
format: ## Apply formatting to project Python files
compile: ## Compile project modules
check: ## Check lock, dependencies, Ruff, Python and shell

#@ Testing
test: ## Run default tests
test-enhanced: ## Run enhanced tests and integrations
test-nemo: ## Run real SDK tests
test-docker: ## Run historical offline Docker tests
test-compose: ## Run offline Compose tests
test-ops: ## Run offline operations tests
test-all: ## Run default and enhanced suites

#@ Images
build: ## Validate and reuse the three historical images
build-native: ## Validate and reuse historical Native
build-hybrid: ## Validate and reuse historical Hybrid
build-evaluation: ## Validate and reuse historical Evaluation
dev-check: ## Build and test current HEAD under temporary tags
images: ## List project image identities and availability
inspect: ## Probe all pinned images
inspect-native: ## Probe Native
inspect-hybrid: ## Probe Hybrid
inspect-evaluation: ## Probe Evaluation
smoke: ## Run infrastructure smoke checks
runtime-validate: ## Validate local runtime policy
runtime-inspect: ## Inspect hardened runtimes
runtime-test: ## Test all hardened profiles
runtime-test-native: ## Test hardened Native
runtime-test-hybrid: ## Test hardened Hybrid
runtime-test-evaluation: ## Test hardened Evaluation

#@ Services
compose-validate: ## Check Compose configuration and profiles
up: ## Start Native
up-native: ## Start Native
up-hybrid: ## Start Hybrid
up-dual: ## Start both gateways
status: ## Show managed service states and endpoints
ports: ## Show current loopback API URLs
health: ## Check HTTP and Docker health
logs: ## Show only sanitized event summaries (TAIL=1..200)
stats: ## Sample service CPU, memory, PIDs and IO
restart: ## Restart managed gateways
recreate: ## Replace managed gateways and rotate synthetic identities
down: ## Remove the managed manual project

#@ Evaluation
evaluate: ## Run offline paired evaluation and export
reproduce: ## Compare archived paired results
integration: ## Run two rounds of dual gateway HTTP contracts
benchmark: ## Measure three local topologies

#@ Verification
verify-fast: ## Run quality and operations tests without Docker
verify-python: ## Check both environments and all Python tests
verify-docker: ## Run real infrastructure and hardened checks
verify-compose: ## Run the full ten-project Compose suite
verify: ## Run full acceptance with a JSON report

#@ Maintenance
clean-dry-run: ## Preview disposable Python cache files
clean: ## Remove only eligible local Python bytecode

#@ Current and historical workflows
doctor-current: ## Validate current release against HEAD and the Engine
doctor-historical: ## Check pinned historical prerequisites
build-current: ## Build or reuse a verified three-image set for this checkout
up-current-native: ## Start local current Native and show the mapped port
up-current-hybrid: ## Start local current Hybrid and show the mapped port
up-current-dual: ## Start both current gateways
integration-current: ## Run paired current Dual HTTP contracts
evaluate-current: ## Reproduce current offline reports in a temporary volume
verify-current: ## Verify Python and current images, runtimes and Compose
verify-historical: ## Explicit alias for pinned acceptance with preflight
verify-reproducibility: ## Independently rebuild and compare current images
verify-final: ## Verify current acceptance and independent rebuilds
clean-current: ## Release only this checkout's current image tags

#@ Platform and CI
platform: ## Report host, runner hints and local Docker observations
capabilities: ## Inspect development tools and optional capabilities
doctor-platform: ## Require a recognized platform and bootstrap tools
doctor-ci: ## Require the default locked Python environment without Docker
test-platform: ## Run offline platform and workflow contracts
verify-platform: ## Check CI prerequisites and platform contracts

#@ Python CI
ci-fast: ## Check platform, quality and focused engineering tests
ci-default: ## Verify default-only dependencies and run the default collection
ci-enhanced: ## Run the enhanced collection and paired evaluation
ci-evaluation: ## Validate dataset, replay reports and compare fresh SDK observations
ci-full: ## Run all Python CI layers locally after setup-all
test-ci: ## Run offline CI contract tests
