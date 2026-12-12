# 从 YAML 到容器配置

[Dockerfile](https://docs.docker.com/reference/dockerfile/) 负责软件版本、路径和默认用户。构建参数 ARG 只在其作用域内参与构建，ENV 可成为镜像默认环境。这里仅固化非敏感默认值。部署选择由宿主[策略文件](../config/docker/runtime.yaml)表达，业务规则仍在 config/security.yaml。两者的版本与摘要分别核对。

## 选择与优先级

1. `./scripts/docker/runtime.sh validate` 离线读取原始字节并计算 SHA-256。v1 文件不得超过 16 KiB，禁用锚点、别名、重复字段、未知字段和类型转换。CPU 为 250–2000 毫核，内存 512–2048 MiB，停止时间 5–30 秒，加固 PIDs 为 32–512。实际值见策略。
2. 命令只选择动作和目标。`compare` 固定先 baseline 后 hardened。目标给出网络、端口和输出路径，公共字段提供资源，Profile 指定权限、临时目录和停止时间。没有可追加任意标志的字符串。
3. 运行参数覆盖对应镜像默认值。基线继承用户，加固显式指定同一用户。两个服务镜像分别默认 native 和 hybrid。正常请求使用临时合成身份与限流配置。无端口的失败用例和清单采集使用 none 网络。
4. [加载器](../scripts/docker/runtime_policy.py)生成参数数组，核验器读取容器实际字段。缺字段或差异会使验收失败。离线配置有效不能证明某台 Engine 已执行该配置。

## 配置生命周期

每轮生成独立身份，子进程按变量名传值。不要保存原始环境、完整 inspect 或含身份的日志。Docker 管理者仍可能从容器元数据读取环境，删除容器也不能替代生产轮换。认证配置缺失、空表、格式错误、限流值无效和模式不兼容分别验证启动失败。不要靠补入默认身份使检查通过。

Compose 已逐字段迁移 user、read_only、cap_drop、security_opt、tmpfs、资源与端口，检查渲染结果和实际容器。Kubernetes 需单独设计 securityContext、临时卷、资源和托管凭据。尚未交付 Kubernetes 部署文件。

## Phase 3.5 · Compose

[配置摘要](../experiments/phase-3.5/compose-configuration.json)区分 YAML 字节、脱敏服务投影和只读客户端输入。哈希不涵盖动态身份。
