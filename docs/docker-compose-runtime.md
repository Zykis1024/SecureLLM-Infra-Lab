# 配置从文件到进程

`compose.sh` 预检本地上下文。[项目对象](../scripts/docker/compose_project.py)固定文件与项目目录，用 `-p` 设置独立名称，并使用受限环境和 `--env-file /dev/null`。Compose 插值发生在解析时，项目名写入归属标签。宿主 shell 的插值变量与容器变量分开处理。服务 environment 覆盖对应 env_file 值，显式运行参数还可覆盖镜像默认设置。本入口不读取用户 .env。

网关按需接收临时合成身份的摘要配置，每个实例限额为三秒一次。客户端经标准输入取得所需临时材料。仅在宿主核对审计，不归档原始环境、请求头或完整 inspect。Docker 管理员仍可查看容器配置，商用需另建凭据托管、轮换和日志权限体系。

## 三层核对

- [源声明](../compose.yaml)通过扩展字段复用约束，解析后用[校验器](../scripts/docker/compose_config.py)核对服务集合、镜像、命令、网络和挂载。摘要仅覆盖脱敏投影。
- Engine 检查 UID/GID 65532、非特权、丢弃全部能力、禁止新增权限、只读根、受限临时目录、1 CPU、1 GiB、128 PID 和 15 秒停止宽限。两个网关加入专用桥，只有回环发布。离线服务只共享报告卷。
- 长驻网关补充进程检查，短任务结束后查配置与退出情况，缺少同等粒度的进程采样。参见[实测](../experiments/phase-3.5/runtime-validation.json)。配置通过只说明所列约束符合预期。

参考 [变量插值](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/) 与 [config](https://docs.docker.com/reference/cli/docker/compose/config/)。
