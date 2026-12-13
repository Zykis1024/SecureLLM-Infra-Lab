# 四类工作负载的边界

```mermaid
flowchart LR
  H[宿主启动器] -->|回环 HTTP| N[gateway-native]
  H -->|回环 HTTP| Y[gateway-hybrid]
  C[integration-client] -->|服务名和 8000| N
  C -->|服务名和 8000| Y
  E[evaluation 断网] -->|写| V[(evaluation-results)]
  V -->|只读| R[evaluation-reader 断网]
  R -->|标准输出| H
```

Native 仅执行本地规则，Hybrid 额外运行 NeMo IORails。两者都是常驻的单 Worker Uvicorn，各自持有限流状态。第三类评测工作负载拆成写入和只读复核两个短任务，直接使用进程内应用。第四类客户端只负责发送真实 HTTP。客户端和评测任务均复用含 HTTPX 的 Evaluation 镜像。两个文件以只读方式挂入客户端，避免重建镜像，代价是运行时仍需对应源码。

## 为什么由宿主协调依赖

客户端可能只测一个目标。静态依赖两个网关会改变单服务实验。启动器先按选择创建实例，核对身份和实际就绪，再定向执行一次性任务，使用 `run -T --no-deps`。容器没有 Docker 控制接口。宿主读取网关审计，核对请求分组和预期判定。评测与两个服务均无启动依赖。

[运行策略](../config/docker/runtime.yaml)提供预算和权限基准。YAML 复用公共字段，宿主比较解析结果、Engine 记录和可观测进程字段。详见[运行配置](docker-compose-runtime.md)与[设计记录](architecture.md)。

## Phase 3.7

Current 将临时镜像声明作为第二份 Compose 文件传入。三种辅助角色使用 Evaluation 镜像。直接容器对照写入当前 Compose 运行目录。 参见[工作流选择](docker-workflows.md)。

## 4.4 的调用方式

[新入口](docker-container-integration-ci.md)按原配置与 profile 启用服务。临时文件只替换 image，集成不需要事先建立 current 或历史标签。第三轮受管流量测试和重建探针分配独立合成身份。
