# 可选的 ModelShield 本地推理路由

仅对显式启用的实例增加 `modelshield-local`。默认关闭，省略 model 仍调用 Mock。模块使用已有 HTTPX 和 Python 3.12。离线回归只用合成服务，无需下载权重或配置云端。

```sh
.venv/bin/python -m pytest -q -W error tests/test_modelshield.py
```

## 运行方式

在已有访问控制设置下，选择 `SECURELLM_MODELSHIELD=loopback` 连接本机 127.0.0.1 的 8080 端口，或选择 `compose` 连接隔离网络中的 modelshield 服务。其余值只有 off 合法。可用 `SECURELLM_MODELSHIELD_VERSION` 标注预期模型版本，缺省为 unknown。只填写公开版本号，日志记录的是配置值。

使用[联合 Compose 覆盖文件](../deploy/modelshield/compose.yaml)前，另行准备兼容服务的 Compose 文件，服务名 modelshield，只接入 internal 的 backend 网络，不映射端口。服务须自行配置模型、公钥、密钥和版本校验。网关只挂入网络，不挂载这些文件。该基线仅在可信单机部署，内部 HTTP 未提供传输加密和服务身份验证。

```sh
docker build --target native -t securellm-gateway:local-test .
export GATEWAY_IMAGE=securellm-gateway:local-test
# 预先设置 MODEL_COMPOSE、MS_MODEL_VERSION、服务配置和 SECURELLM_API_KEY_DIGESTS
docker compose -p local-chat -f "$MODEL_COMPOSE" -f deploy/modelshield/compose.yaml up -d --wait
docker compose -p local-chat -f "$MODEL_COMPOSE" -f deploy/modelshield/compose.yaml port gateway 8000
```

按查询到的本机端口访问 POST `/v1/chat/completions`，授权沿用原网关。示例请求如下。

```json
{"model":"modelshield-local","messages":[{"role":"user","content":"简述水循环。"}],"max_tokens":32,"stream":false}
```

消息计数与字符限制沿用网关规则。本地路径允许首条 system，随后 user 与 assistant 交替，最后为 user。max_tokens 为 1–128 的整数，默认 128。请求不接收路径、上游 URL 或版本参数。只支持非流式单候选，保留 stop 和 length。网关对输入和最终输出分别执行当前策略，拒绝后不再次生成。

## 故障和审计

- 每次本地调用只发送一次，不预留或结算云端费用。即使同时配置云端，本地故障也不会改走云端。网关重新生成 X-Request-ID，仅向后端传递该 ID、生成预算和必要的协议字段。上游必须回传同一 ID。
- 生成预算 15 秒，网关总等待 16.5 秒，连接上限 1 秒。客户端断开时取消请求并等待传输任务退出。日志可见 499，已断开的客户端不会收到响应。网关存活探针不代表模型已经就绪。
- 请求或上下文超限返回 422，策略拒绝返回 403，繁忙、未就绪或连接失败返回 503，超时返回 504，非法响应或关联 ID 错误返回 502。上游 JSON 需是单候选 assistant 文本，请求和响应分别限制在 128 KiB 内。
- local_inference 事件记录配置版本、调用耗时及结果。启用指标时 securellm_local_inference_total 按固定结果分类。它反映输出审核前的模型调用，最终响应以 request_completed 为准。请求 ID、原始对话和凭据均不作为指标标签。
- 关闭时使用相同的两个 Compose 文件和项目名执行 down。单进程部署可将开关置为 off 并重启，恢复原有请求契约。无需变更默认 compose.yaml。

## 运行时隔离监控

启用本地路由与指标后，每次抓取 /metrics 会向固定后端请求 /runtimez。并发抓取合并，结果最多复用 500 毫秒。探测总预算 550 毫秒，响应上限 512 字节。旧后端缺少此接口、响应异常或超时均标记 unreachable，网关其他指标继续可用。模型服务独立执行准入与取消，隔离后网关返回 503 runtime_untrusted，保留审计关联，不回退到云端。指标仅用于观测，无法证明受损主机的可信性。

可选的 ARM64 监控叠加层使用与已有观测实验相同的镜像摘要。先按 monitoring.yaml 中的摘要拉取两个镜像，再在已配置联合环境的同一终端运行以下命令。第三个文件同时用于启动与清理。

```sh
export RUNTIME_MONITOR_DIR="$PWD/deploy/modelshield" OBS_PORT=13000
monitor() {
  docker compose -p local-chat -f "$MODEL_COMPOSE" -f deploy/modelshield/compose.yaml \
    -f deploy/modelshield/monitoring.yaml "$@"
}
monitor up -d
monitor exec prometheus promtool test rules /etc/prometheus/rules.test.yml
# 查看 http://127.0.0.1:13000 后回收本次实验
monitor down
```

[告警规则](../deploy/modelshield/rules.yml)每 2 秒评估一次。策略漂移和持续压力触发隔离后立即告警，监控缺失持续 6 秒告警，计数停滞或启动过久持续 30 秒预警。按原因检查内核配置、内存和任务数或抓取链路。确认后替换实例，再核对 verified、检查计数递增和就绪状态。仅在可信本机使用匿名只读面板，时序数据保存在临时卷。未配置外部通知，Prometheus 自身停机需独立监控。

## 三副本滚动升级

[pool.yaml](../deploy/modelshield/pool.yaml) 在网关联调配置之后启用 pool 模式。单机部署运行一个网关进程。固定的三个 DNS 名称分别为 modelshield、modelshield-b、modelshield-c。各副本使用 ModelShield 的只读快照模式，服务不发布宿主端口。网关用户需要非零的 MS_UID 和 MS_GID，与信任目录属主一致。只读挂载 MS_AUTHORITY 目录，不要单独挂载会被原子替换的 trust.state 文件。独立固定 MS_MODEL_ID 以及初始化时的 MS_TRUST_INSTANCE。

每次请求并发读取副本 /releasez，单次预算 650 毫秒，响应上限 1024 字节。完成探测后打开一次正式状态，检查目录外配置的实例、模型、校验和、序号、发布者和撤销标记。只在当前已接受清单的就绪空闲副本间轮询。选择与占用之间没有异步等待。只发送一次生成请求，校验返回的清单摘要。连接中断后客户端可能无法确定结果，不自动重发或回退旧版本。

提升版本必须通过受信控制端的 promote 命令完成。在提交后检查 /metrics 中 securellm_pool_active 每个旧槽位降为零，再检查服务 /readyz 的 busy 为 false，方可替换。securellm_pool_authority_valid 降为零触发告警。每个槽位沿用运行时探针与告警，升级过程中暂时离线也会产生告警。对照测试见 [副本路由测试](../tests/test_replica_pool.py)。

此协议依赖私有网络、可信宿主和原子文件系统。清单回显用于检测错路由，未提供传输身份认证。进程会拒绝已经观察过的状态倒退。重启后需要信任持久化目录，无法防御管理员回滚完整磁盘。两个工作进程不会共享占用计数。所有副本不可用时本地路由返回 503，默认 Mock 请求不受影响。

## 多网关一致性实验

[consensus.yaml](../deploy/modelshield/consensus.yaml) 与只读副本清单一起使用，替代单网关的两个覆盖文件。东、西两个网关分别使用 control-east 和 control-west 两个服务名，各自仅连接本侧准入网络。两个代理连接三个 etcd 3.6.8 成员。代理只公开 GET /current、POST /claim、POST /permit 和 POST /release。成员与代理均不映射宿主端口。默认路由、认证、内容审核和限流配置保持独立。这里的全局互斥只针对推理槽位。

部署前按摘要拉取清单中的 etcd 镜像。MS_KV 下预建 kv1、kv2、kv3 三个 0700 目录，属主为 MS_UID 和 MS_GID。独立发布进程的 /catalog 仅保存受信 ModelShield 控制端通过签名、发布者、版本及模型内容检查后导出的快照，按清单摘要分目录存放 0600 的 trust.state。网关不挂载这些目录。模型、密钥、原文和令牌不得写入 etcd。固定集群成员和实例标识，保留所有数据目录。

在临时 operator 容器内运行 `python -m app.coordination` 并附加以下参数。成功写入返回正修订号，条件不满足返回 0。通信不确定时先读取状态，禁止盲重发。

| 操作 | 用法与约束 |
| --- | --- |
| elect TTL | 3 至 180 秒的单次租约，返回控制键的创建修订号作为令牌。到期后由运维端重新竞争 |
| publish TOKEN 0 - MANIFEST | 只允许初始化一次 |
| current | 线性一致读取当前发布键的修改修订号 E |
| publish TOKEN E BASE MANIFEST | BASE 是准备候选时旧状态的校验和。检查控制键的创建修订号和节点名、旧版本、候选序号、未排空标志后提交 |
| drain TOKEN NEW OLD | 检查新旧修订号及全部旧占位，原子清除待排空标志。还要独立确认旧副本空闲再替换 |

每次准入先并发探测，再读取当前状态。占位事务再次核对 E。已获准的旧请求可以完成。旧读者无法在切换后补领旧名额。每个占位绑定修订号、槽位、节点与随机数。释放需要完整匹配。丢失确认时仅重试条件删除，绝不重发推理。读取可切换到其他成员，失去多数派时拒绝本地请求。详见 [etcd 事务与租约](https://etcd.io/docs/v3.6/learning/api/) 和 [etcd 证书认证](https://etcd.io/docs/v3.6/op-guide/security/)。

将两个网关的 /metrics 都加入名为 modelshield 的抓取任务。分别检查 securellm_control_revision、securellm_control_failures_total、securellm_control_pending_releases 和 securellm_control_quarantined。空闲网关在下次抓取或请求时刷新修订号。ModelShieldTicketStalled 告警持续 6 秒触发。进程退出会丢失本地计数，排空以 etcd 事务为准。

**无法确认推理已结束时保留占位。** 代理重启或租约过期均不会解除。先停止相关入口，隔离旧进程与副本，核对版本、占位和生成审计，在受信环境确认无在途请求后按原所有者和随机数条件释放，再次执行排空。无法证明时保持阻断。禁止按时间或批量删除占位。

### 控制面双向认证与密钥隔离

启动顺序见 [ModelShield 集成驱动](https://github.com/Zykis1024/ModelShield-CPP/blob/codex/release-workload/integration/modelshield/identity.py)。仅启动三个成员，提取同一镜像内的 etcdctl，再使用一次性 root 身份配置 [etcd RBAC](https://etcd.io/docs/v3.6/op-guide/authentication/rbac/)。验证启用后销毁实验用管理员私钥，最后启动其余服务。不能单独用 compose up 跳过初始化。实验生成的临时 CA 不适用于持久生产集群。

| 身份 | 凭据与授权 |
| --- | --- |
| gateway-east / west | 本侧客户端证书、代理签发根。无 etcd 凭据、发布目录和成员网络 |
| broker-east / west | 独立的服务证书和 etcd 客户端证书。读本模型的 release 与两侧占位，仅可写本侧 held 目录 |
| operator-east / west | 独立临时容器，可读全部占位。仅可读写本模型的 release、controller、initialized、pending 和 drained |
| kv1 / kv2 / kv3 | 每成员单独持有服务证书和对等证书。对等网络使用独立签发根 |

MS_PKI 下每个进程仅挂载对应的只读子目录。私钥属主与进程一致，权限为 0600。成员关闭 HTTP 网关。服务通过固定的 etcdctl 二进制和原生 gRPC 使用证书通用名登录。条件事务需要同时检查两侧占位。不得把发布证书或可访问 Docker 的套接字挂给代理。

[TLS 入口](../app/control_tls.py) 要求 TLS 1.3，客户端验证服务端 DNS SAN。代理从 TLS 握手提取唯一 URI SAN，格式为 `urn:modelshield:<instance>:gateway:<side>`。每次请求校验有效期和 DER 证书的 SHA-256 指纹。客户端传入的身份请求头无效。占位绑定稳定的侧别和随机数，允许合法的新证书接续释放。

### 在线轮换

1. 受信宿主先准备按证书指纹命名的只读目录，放入 client.crt 与 client.key。用同目录原子重命名更新代理 accepted 文件，每行一个小写指纹，最多保留两个。验证新旧客户端均获准。
2. 原子替换客户端 current 文件，内容为新指纹且无换行。确认端到端推理和旧占位释放，再从 accepted 移除旧指纹。旧连接在下次请求被拒绝，已进入推理的请求按原有协议排空。
3. 轮换服务端时，先在网关 ca.crt 中同时信任两代签发根。代理按同样的目录结构切换 server.crt、server.key 和 current。每次新握手独立读取版本。验证新叶证书后移除旧根并重新请求。缺失或损坏的代次会拒绝连接。切换中断时仅可回到仍有效且仍获准的版本。
4. 检查 securellm_control_connection_denials_total 和 ModelShieldControlConnectionDenied。告警覆盖本地凭据读取失败、连接失败与 403。核对代理 admission_denied 事件与网络状态，不把每个连接失败都视为证书入侵。

该单机实验信任宿主、签发流程和控制进程。传统单机与单网关基线仍使用 HTTP。网关证书通过指纹移除撤销，未部署通用 CRL 或 OCSP 服务。etcd 成员换根、跨主机容灾及完整存储回滚保护不在此次演练内。

## 推理数据面与请求授权

consensus 模式必须配合[推理端部署驱动](https://github.com/Zykis1024/ModelShield-CPP/blob/codex/release-workload/integration/modelshield/dataplane.py)。先移除旧的明文副本。副本使用固定服务名及对应 DNS SAN。网关的 /identity/data 保存独立信任根、当前选择器、续签计数及按证书指纹命名的代次目录。代理的同名目录只含连接本侧签发服务的 client.crt、client.key 和 servers.crt。两个方向的证书根与控制面分开。证书指纹为叶证书 DER 的 SHA-256 小写十六进制。密钥文件保存随机 32 字节的小写十六进制编码，直接使用 64 个 ASCII 字节作为 HMAC 密钥，文件都不带换行。

1. 网关用 TLS 1.3 双向认证探测 /releasez，校验服务名、发布者、版本、清单和进程随机标识。运行时探针也必须走该通道。
2. 占位成功后，向本侧代理 POST /permit。请求带原占位和 binding，后者只包含 credential、boot、manifest、request_id、timeout、digest。digest 取最终发送的 UTF-8 正文字节的 SHA-256。代理核对发布状态，通过单个 etcd 条件事务再次检查发布修订号和占位所有权，并创建唯一签发标记。网关在申请前加载一次证书和密钥，以叶证书指纹作为 credential，发送时复用这份 TLS 上下文。签发服务校验该指纹仍在本侧有效代次内，自行选择时间和随机数。
3. 仅向选定副本发一次 POST。X-ModelShield-Grant 由内部生成，禁止采信外部同名头。副本校验身份和授权后才允许进入推理。签发被拒绝时释放未发送的占位。推理结果不确定时保留占位。条件释放同时删除签发标记。

已签发授权在短有效期内可以完成。推理进程不逐次查询 etcd。可信宿主、代理和推理服务共享责任，宿主须保持时钟同步。用户级 API 鉴权、限流与审核仍由入口承担。控制面与推理数据面的更新相互独立。

## 自动续签和密钥托管

[宿主签发器](https://github.com/Zykis1024/ModelShield-CPP/blob/codex/release-workload/integration/modelshield/workload.py)根据固定的两个网关、三个副本生成短期叶证书。有效期为 15 分钟，提前 5 分钟续期。三个副本均确认已加载新身份后，控制器才会切换网关。旧代次保留至少 12 秒。代次目录只读，禁止原地改写客户端私钥或用软链接切换证书。退役后即使持有旧 TLS 长连接也无法再次获准推理。

| 边界 | 验收要求 |
| --- | --- |
| 代理到签发服务 | 每侧独立内网和 CA，仅允许本侧代理的 URI SAN 和固定叶证书指纹。禁用代理环境变量和重定向 |
| 签发服务 | 仅公开 POST /sign。单个只读密钥文件原子更新，最多两代。按代次及槽位选择密钥，没有密钥导出或任意字节签名接口 |
| 授权失败 | 关闭本次准入，按原随机数释放尚未发出的占位，不重试签发，不向另一侧转发请求 |
| 监控 | 检查 securellm_workload_expiry_seconds、securellm_workload_renewal_failures_total、securellm_workload_permit_failures_total。距到期不足 180 秒、轮换失败和授权失败分别触发告警 |

签发服务离线时检查本侧容器、只读凭据和网络，恢复后通过新请求验证。副本确认不齐时保留仍有效的一代并重试，不得手工提前切换网关。签发服务是隔离的软件进程，宿主和推理副本也接触各自所需的密钥。控制面、探针及签发服务自身的引导凭据有独立生命周期。跨主机高可用、硬件托管和自动换根不在本实验范围内。
