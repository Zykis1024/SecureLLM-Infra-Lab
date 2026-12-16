# 五分钟项目演示 · Offline walkthrough

[中文首页](../../README.md) · [English](../../README.en.md) · [系统图](../system-design.md) · [对应代码](report.py)

## 准备

从仓库根目录操作，准备 Python 3.12 和 uv。依赖首次同步需要网络或完整缓存。演示无外部模型调用，不读取本机 DeepSeek 密钥。输出为静态 HTML，关闭页面即可结束。

```bash
uv sync --cache-dir .uv-cache --locked --no-build --python python3.12
.venv/bin/python -B -m docs.demo.report
```

在本机打开生成的 `artifacts/demo/gateway.html` 和 `artifacts/demo/latency.html`。在 macOS 上可以执行 `open artifacts/demo/gateway.html artifacts/demo/latency.html`。无需启动 HTTP 服务。两页是演示专用报告，分别使用当前请求结果与历史数据。

## 00:00–01:30　三次真实 ASGI 请求

![离线网关报告](../media/gateway.png)

> 同一个聊天入口收到了三条合成消息。我同时观察返回值和模型调用次数。邮箱在生成之前已被替换。最后一次请求被输入规则拒绝，因此 Mock 连一次都没有调用。

打开[检查管线](../../app/security/pipeline.py)，指出输入与输出是两个独立阶段。程序用临时身份调用 FastAPI，通过审计事件核对判断，再由计数适配器验证调用次数。返回值或决策漂移会使脚本失败。演示不写入请求头或原始审计日志。

## 01:30–02:30　解释一次输出检查

切换到[时序图](../system-design.md)。指出云端生成完成后仍可能触发拒绝。模型可能已产生费用。审核后 SSE 需要等待完整内容，客户端首屏不能用上游首片段时间代替。演示无需执行任何付费命令。

## 02:30–03:40　比较两种检查模式

![历史性能样本复算报告](../media/latency.png)

> 这里用相同并发档比较 Native 和 Hybrid。每组由三批共 240 个请求组成。横条是客户端 P95，越短表示这组样本中的尾部延迟越低。不要把 Mock 结果解释为真实模型响应速度。

`latency.html` 从 [Phase 6 样本](../../experiments/phase-6/preview.json)重新计算并验证摘要。图中的 Workers 指发起请求的客户端线程数。它与 [Phase 8.1 主线摘要](../../experiments/phase-9/baseline.json)来自不同次运行，数值无需相等。

## 03:40–05:00　证明交付和恢复

打开[证据索引](../../experiments/README.md)，用一次构建的源码树、平台、镜像层和 ID 解释复现范围。展示[故障回退](../rollback-runbook.md)与[单节点伸缩实验](../phase-5.7-report.md)。若现场没有 Docker，明确这是历史记录。保持本机长期运行的环境不变。

## 截图维护

两张图来自桌面 Chrome 无头模式，视口 1280 × 610，缩放 100%。重新运行脚本并检查页面没有身份信息、私库界面或浏览器账号。只提交经复核的视口截图。示例在 macOS 中将新图保存到本地忽略目录。

```bash
for scene in gateway latency; do
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
    --headless --disable-background-networking --disable-sync --no-first-run \
    --user-data-dir="$PWD/artifacts/demo/browser" --window-size=1280,610 \
    --hide-scrollbars --screenshot="$PWD/artifacts/demo/$scene.png" \
    "file://$PWD/artifacts/demo/$scene.html"
done
```

**English** · Run the first two commands above at repository root. Open both HTML files locally. The first validates allow, mask and block using a temporary identity. The second verifies and plots archived client-side P95 for two Mock gateways. Neither page starts a server or contacts a model provider.
