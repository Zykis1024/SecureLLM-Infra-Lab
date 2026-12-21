# 从一条请求读懂三个项目

[中文首页](../README.md) · [English overview](../README.en.md) · [网关学习中心](learning-center.md)

先看模型收到了什么，再看模型为什么能被加载，最后检查交付程序是否符合策略。每节都先预测结果，跑完后用一处源码解释它。命令从各自仓库根目录执行，只使用合成输入。三个仓库可以分别运行。

## 第一课　网关怎样决定是否调用模型

建议用时 30 分钟。准备 Python 3.12 和 uv。首次安装需要依赖源或已有缓存。无需外部模型、Docker 或 API 密钥。

```sh
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -B -m docs.demo.report
```

打开 `artifacts/demo/gateway.html`，用下表核对刚才运行的结果。另一个文件 `latency.html` 展示历史数据。

| 输入 | HTTP | 模型看到的最后一条消息 | 模型调用次数 |
| --- | ---: | --- | ---: |
| `hello` | 200 | `hello` | 1 |
| `demo@example.com` | 200 | `[EMAIL]` | 1 |
| `[DEMO_BLOCK]` | 403 | 未发送 | 0 |

1. 在 [演示脚本](demo/report.py) 找到客户端如何把请求交给 FastAPI。
2. 在 [应用工厂](../app/factory.py) 找到 `chat`，沿着 `pipeline.input`、模型调用和 `pipeline.output` 读一遍。
3. 对照[输入检查](../app/security/input_guard.py)和[输出检查](../app/security/output_guard.py)。解释两个 200 响应为何不代表相同的处理过程。

**自测**　输入检查和输出检查都可能返回 403。哪一种情况下，模型可能已经完成推理？找出能在审计记录里区分这两种结果的证据。

## 第二课　为什么签名有效的模型仍会被拒绝

在 [ModelShield-CPP](https://github.com/Zykis1024/ModelShield-CPP/blob/main/README.zh-CN.md) 按快速开始准备 CMake、Ninja、OpenSSL 和 libsodium。两个演示都用临时材料，无需下载 GGUF。

```sh
sh examples/quickstart.sh
python3 -I examples/trust_demo.py --cli build/quickstart/modelshield-cli
```

先在输出里找到 `signature_invalid`、`authentication_failed` 和 `rollback_denied`。分别对照[签名验证](https://github.com/Zykis1024/ModelShield-CPP/blob/main/src/signature.cpp)、[分块解密](https://github.com/Zykis1024/ModelShield-CPP/blob/main/src/sealed_stream.cpp)与[发布者信任库](https://github.com/Zykis1024/ModelShield-CPP/blob/main/src/trust.cpp)。

**自测**　接受序号 2 后，一次性许可允许加载序号 1。重启之后，为什么最高记录仍是 2？在[演示](https://github.com/Zykis1024/ModelShield-CPP/blob/main/examples/trust_demo.py)中找到重复使用许可的结果。

## 第三课　同一份程序为什么有两种审计结论

在 [BinaryGuard](https://github.com/Zykis1024/BinaryGuard/blob/main/README.zh-CN.md) 运行下列只读复验。Python 3.9 及以上即可，使用已归档的记录。

```sh
python3 -I tests/evidence.py
python3 -I tests/joint_record.py
```

查看[角色对照报告](https://github.com/Zykis1024/BinaryGuard/blob/main/experiments/phase-5/arm64/negative.json)，比较两项程序的 `sha256` 与 `elf.dependencies`。再读[角色策略](https://github.com/Zykis1024/BinaryGuard/blob/main/policies/modelshield-v1.json)和[判定实现](https://github.com/Zykis1024/BinaryGuard/blob/main/src/policy.cpp)。要生成全新的报告，按 BinaryGuard 快速开始在 Linux 或 Docker 中运行样例。

**自测**　为什么推理服务允许依赖 `libm.so.6`，而同一份文件充当发布工具时会被拒绝？解释退出码 0、1、2 分别告诉调用方什么。

## 串起来看

画两条路径。先画 [网关](../app/factory.py) → [本地适配器](../app/modelshield.py) → [推理服务](https://github.com/Zykis1024/ModelShield-CPP/blob/main/server/service.cpp)，再画构建 → [静态审计](https://github.com/Zykis1024/BinaryGuard/blob/main/src/audit.cpp) → [发布资格复核](https://github.com/Zykis1024/ModelShield-CPP/blob/main/docs/clearance.md)。指出哪些操作每次请求都会发生，哪些只在加载或发布时执行。

进阶练习可选[共享限流与预算](distributed-quota.md)、[双上下文实验](https://github.com/Zykis1024/ModelShield-CPP/blob/main/docs/parallel.md)和 [LLVM IR 审计](https://github.com/Zykis1024/BinaryGuard/blob/main/docs/ir-evidence.md)。

## English walkthrough

Run the three command blocks above from the gateway, ModelShield and BinaryGuard checkouts respectively. Each exercise uses synthetic inputs or archived results. The first two need the dependencies listed in their quickstarts.

| Exercise | What to explain after running it |
| --- | --- |
| [Gateway](../app/factory.py) | Compare the two successful responses in `artifacts/demo/gateway.html`. Find the call that masks the address. Explain why input and output rejection can both return 403 but differ in generation count. |
| [ModelShield](https://github.com/Zykis1024/ModelShield-CPP/blob/main/README.md) | Locate the signature, authentication and rollback refusals. Explain why a one-use recovery permit leaves the high-water mark intact. |
| [BinaryGuard](https://github.com/Zykis1024/BinaryGuard/blob/main/README.md) | Verify the archived evidence. Find two identical digests with different dependency decisions and identify the policy that accounts for them. |

Finish by drawing the request path and the build path separately. Place the gateway, loader and static auditor at the points where each one runs.
