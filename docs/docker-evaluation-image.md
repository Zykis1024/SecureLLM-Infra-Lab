# 独立批处理容器

```bash
./scripts/docker/build-evaluation.sh
./scripts/docker/inspect-evaluation.sh
./scripts/docker/test-evaluation.sh
docker run --rm --network=none securellm-evaluation:latest validate
```

镜像入口是 `python -m evaluation`，默认打印帮助。没有服务端口、Uvicorn 常驻进程或 HTTP 健康探针。任务通过进程结束状态交付结果。评测程序用 HTTPX ASGITransport 在进程内调用应用和现有测试适配器，不能代替发布端口、Uvicorn 生命周期或真实网络对照。

## 材料与来源

- evaluation 组显式声明 HTTPX，并选择 nemo extra。构建不启用 dev 组。
- 使用原有 datasets/security/v1/cases.jsonl 和 manifest.json，校验数量、标签、顺序与 SHA-256。策略、标记配置和 uv.lock 与构建清单关联。
- 由干净源码生成 /opt/securellm/build-source.json，含完整 revision、已检查的 clean、输入清单摘要和锁摘要。/app 无 Git 的镜像从该记录读来源。元数据缺失、格式无效、全零或锁不匹配即失败。镜像检查还比对 OCI 标签与工作区输入。
- 宿主机继续从 Git 读实际提交和状态。实验 Manifest v1 的 conditions 在容器内增加 source_kind 与 build_inputs_sha256。既有严格 reproduce 逻辑和历史归档均保留。构建来源记录不提供签名证明。

## 结果导出与复核

[测试程序](../scripts/docker/batch.py)创建独立、无外网、无挂载的容器，以非 root 身份在容器自身新目录 /tmp/report 写出结果。先 validate，再分别执行 native、hybrid 和两次 both。容器退出后用 docker cp 导出到运行目录下的独立子目录。第三个复核容器在启动前只接收两份输出，执行 reproduce。业务数据留在本次忽略目录，公开归档只保留必要摘要。

同条件复现比较条件、样本、汇总与差异表。跨环境检查另行核对每条观察、指标与关键报告摘要，只允许来源、平台、解释器和锁等明列字段变化。目标阶段的教学标记是否符合业务标签，与调用契约是否正确分开统计。详见[评测结果](../experiments/phase-3.3/evaluation-comparison.json)。

任务退出非零时检查输出目录必须尚不存在、数据集完整性、来源记录和 SDK。超短任务可能在 stats 采样前结束，空快照表示未测得。

## Phase 3.4 · 容器运行验证

`./scripts/docker/runtime.sh test evaluation` 禁用网络，四次独立导出绑定到各自目录，再以只读方式输入两轮报告。详见[写入生命周期](docker-readonly-filesystem.md)。

## Phase 3.5 · Compose

[存储流程](docker-compose-storage.md)区分离线写入、离线只读和联网客户端。只有最后一项使用两个只读源文件。
