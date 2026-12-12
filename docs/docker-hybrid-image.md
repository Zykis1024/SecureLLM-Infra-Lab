# Hybrid 网关在 Linux ARM64 上的运行路径

启动已核验的 Desktop 并在项目根目录执行。宿主机需要 .venv-nemo，镜像独立安装自身依赖。

```bash
./scripts/docker/build-hybrid.sh
./scripts/docker/inspect-hybrid.sh
./scripts/docker/test-hybrid.sh
```

锁定的 [NeMo Guardrails 0.25.0](https://pypi.org/project/nemoguardrails/0.25.0/) 提供检查框架。这里沿用项目的 [IORails 集成](../app/security/nemo.py)，将可信 YAML 教学标记交给两个现有检查流程，生成端仍为 Mock。SDK 与传递依赖通过 Linux ARM64 的锁定安装和运行共同验收，不能仅依据主包的 wheel 类型判断整套依赖兼容。参考 [NVIDIA 文档](https://docs.nvidia.com/nemo/guardrails/latest/)。

## 怎么判断增强路径运行了

1. 检查目标明确默认 SECURELLM_GUARDRAILS_MODE=hybrid，身份和限额在启动时注入。沿用 2 秒应用检查超时。缺少 SDK、配置无效或启动失败须明确报错。
2. inspect 以 --network=none 启动临时解释器，导入真实组件，创建 NemoAdapter 并执行异步 startup 与 shutdown。适配器确认类型为 IORails。
3. 服务启动完成后健康探针访问 /health。对照程序另向回环端口发送正式聊天请求，验证每组事件为 v3、引擎模式、配置版本、阶段、动作和状态。
4. 正常请求依次经历 Native 输入、NeMo 输入、Mock、Native 输出、NeMo 输出。原生先拒绝时终止后续处理。附加的两个教学标记用例检查 NeMo 分别在输入、输出阶段终止请求。只记录稳定行为和摘要。
5. 复核同一容器停止、重启、再次请求及删除重建。单进程额度随重启重置。两个模式均限制为一核与 1 GiB 做同条件观测。

对照数据见[正式记录](../experiments/phase-3.3/behavior-parity.json)。仅覆盖本机 ARM64、合成文本和现有正则流程。无真实模型、GPU、远程推理、生产可用性或多副本状态保证。

## Phase 3.4 · 容器运行验证

`./scripts/docker/runtime.sh test hybrid` 在 1 GiB、只读根和 64 MiB 临时目录下验证 SDK 初始化。额外两项请求检查输入、输出规则和审计，见[验收结果](../experiments/phase-3.4/hybrid-validation.json)。

## Phase 3.5 · Compose

[Hybrid 服务](docker-compose-architecture.md)独立加载 NeMo。双网关下也执行 48 项契约对照，限流状态不共享。
