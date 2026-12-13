# 容器集成的可观察契约

## 运行边界

在 [Compose 声明](../compose.yaml) 中校验显式配置，再检查合并后的有效配置与已创建的实际容器。源文件中的两个客户端绑定必须显式设置 create_host_path 为 false，渲染时允许省略对应假值，实际文件必须存在且只读。只读绑定的两项输入为 integration/compose/client.py 和 scripts/docker/parity.py。检查每个消费者的镜像、用户、命令、网络和挂载。策略采用 65532:65532、init 关闭、只读根、丢弃所有 capabilities、禁止新增权限、1 CPU、1024 MiB、128 PID、64 MiB 临时目录和 15 秒停止宽限。详见[运行策略](../config/docker/runtime.yaml)。

```mermaid
flowchart LR
 T[同组合成用例] --> H[宿主参考进程]
 T --> L[宿主回环动态端口]
 T --> I[内部客户端]
 I --> S[Compose 服务名 8000]
 S --> G[同一模式容器]
 L --> G
 H --> V[规范化比较]
 G --> V
 B[历史摘要] --> V
```

网关只发布 127.0.0.1 的动态端口。内网客户端在 gateway-network 验证解析结果与当前容器一致。三组网关分别要求 1、1、3 次匹配，最后一次是替换后的健康访问。禁止用服务集合、客户端成功退出或空的差异表单独证明成功。

|拓扑及模式|每条路径的用例位置|回环审计组|内部审计组|
|---|---:|---:|---:|
|native/native|22|19|19|
|hybrid/hybrid|24|21|21|
|dual/native|22|19|19|
|dual/hybrid|24|21|21|

每条路径共 92 个位置，涉及 24 个不同名称。每条容器访问路径的 80 个业务分组不含四套各 3 个 GET。校验状态集合 200、400、401、403、422、429，以及具体响应、头、请求标识和审计顺序。回环核对后，独立宿主执行并等满额度窗口，再对照内部客户端产生的日志增量。三份规范化摘要须与 Phase 3.4 的相应模式一致。Hybrid 专项包含 nemo-input 和 nemo-output。身份临时生成，按需传递，不输出值和注册表。

## 就绪和替换

```mermaid
flowchart LR
 C[create 并 start] --> R[running]
 R --> H[HTTP 健康响应]
 H --> D[引擎 healthy]
 D --> T[契约和生命周期]
 R --> F[早退或超时]
 H --> F
 D --> F
 F --> X[阻断并回收]
 T --> X2[检查退出与资源]
```

从创建前记录累计 running、HTTP、healthy 毫秒。运行与 HTTP 默认分别轮询 20 秒，健康状态 35 秒，单次健康请求 1 秒。轮询中遇到 OOM 或异常终止即失败。双实例并行等候。重复 up 保持 ID。定向 stop、start、restart 保持 Native ID，recreate 必须改变 ID，重新检查映射、健康与业务。Hybrid 的 ID、启动时刻与响应保持有效。重建后探针与流量测试使用不同合成身份。若测量超过三秒，不将额度恢复归因于重启。计划停止只接受未 OOM、退出 0 或 143、端口释放且正常关闭。短任务须退出 0 且未 OOM。

## 离线存储

```mermaid
flowchart LR
 A[断网 validate] --> B[分别运行两种模式]
 B --> C[first 双模式]
 C --> D[普通 down 留卷]
 D --> E[只读复核第一轮]
 E --> F[second 双模式]
 F --> G[复现与防覆盖核验]
 G --> H[删除专属卷并复查]
```

evaluation 与 evaluation-reader 都禁用网络，同一命名卷挂到 /var/tmp，前者读写、后者只读。四组独立 ID，六个模式结果集。校验文件集、数据集、提交与架构、逐样本结果及汇总。每组每模式 60 个有效样本且契约一致，另报标签匹配数。reader 复现后重读 first。按实际项目和双标签回收，失败时保留首因。

## 最终判据

[协调器](../scripts/ops/container_ci.py) 汇总实际观测并在完成清理后输出 schema 1、role docker 联合回执。旧版仅镜像输出缺少运行字段，不能通过。质量门要求两个依赖 success，核对角色、schema、checkout、tree、run、attempt、平台、锁及摘要格式，检查三个独立目标、first 输入对应、selected_round 等于 2、五项 links、四组 counts、dns、operations、peer、samples、persisted、reproduced 与 cleaned。固定集合用严格类型的 JSON 对照。Python 回执提供收集验证摘要，不提供镜像锁。质量门不重新执行 HTTP，也不对远端日志做密码学签名认证。运行阶段核验详细观测，独立[离线校验](../experiments/phase-4.4/verify.py)复核实际归档关系。

[运行说明](docker-container-integration-ci.md) · [证据目录](../experiments/phase-4.4/README.md)
