# 如何辨认两种缓存

`./scripts/docker/benchmark-images.sh native` 先做一次禁用构建层缓存、使用新项目缓存 ID 的构建，随后做三次相同输入构建、三次注释变化实验和两次离线同步。Hybrid 和 Evaluation 只做前两类实验。详见[测量数据](../experiments/phase-3.3/build-measurements.csv)。

## 层复用

Buildx 是调用入口，BuildKit 执行构建图。构建步骤和输入可复用时，可直接返回已有步骤结果。清单与 uv.lock 先进入 builder，应用代码只进入 runtime。修改 app/main.py 的临时副本时，安装步骤具备复用条件。改锁则会影响安装层。构建日志的 CACHED 行可计数，不能直接代表下载命中率。参考 [Docker 缓存优化](https://docs.docker.com/build/cache/optimize/)。

## 包复用

[Dockerfile](../Dockerfile) 的 RUN 将指定缓存挂在 /root/.cache/uv。uv 使用 copy 模式把包复制入虚拟环境，避免依赖跨文件系统的硬链接。共享缓存采用 locked，构建结束后依赖环境可独立运行。[uv 容器指南](https://docs.astral.sh/uv/guides/integration/docker/)解释了缓存和跨目录复制。[锁同步说明](https://docs.astral.sh/uv/concepts/projects/sync/)解释了 --locked 的约束。

默认项目 ID 为 securellm-uv-linux-arm64-py312。基准测试按目标运行 ID 单独分配 CACHE_ID。首轮 --no-cache 禁用构建层复用，已有基础镜像仍保留。首次使用 --no-cache-filter native-builder 的实验缺少 pydantic-core，无法据此证明挂载复用。现在先以 UV_OFFLINE=0 明确预热，再以 --network=none 配合 UV_OFFLINE=true 和 UV_OFFLINE=1 两种等效拼法改变步骤缓存键。两次都断言 uv sync 确实执行。安装步骤实际执行且成功才支持包可离线复用的判断。镜像元数据解析或基础层获取仍可能访问 Registry。

## 排错

- 若命中步骤未知，保留 unknown，核对 BuildKit 的 plain 输出格式。
- 若离线同步缺包，核对平台、缓存 ID、锁、构建阶段及前次是否成功。缓存可由引擎回收。
- 时间从调用 Buildx 前到其退出，含导入本地引擎。共享基础层、系统负载和远程源都会改变测量。
- 不清空其他仓库缓存。使用 `docker system df` 查看当前整体占用。

## 2026-12-12 实测

下表单位为 ms。首列为新缓存 ID 单次测量，后续为相同输入三次，均已预载基础镜像。每行首轮可解析到 2 个 CACHED 步骤，uv 安装实际执行。后续列的计数针对每次重建。

|目标|新缓存|相同输入原值|最小 / 中位 / 最大|后续 CACHED 步骤|
|---|---:|---|---|---:|
|Native|2425.709|223.012、213.319、224.246|213.319 / 223.012 / 224.246|7|
|Hybrid|338281.854|2587.980、794.546、785.462|785.462 / 794.546 / 2587.980|7|
|Evaluation|166430.627|833.476、815.188、808.544|808.544 / 815.188 / 833.476|11|

Native 注释实验三次分别 498.199、642.568、671.965，按升序恰好是最小值、中位数和最大值。每次 4 个 CACHED 步骤，安装命中，应用输入摘要和层输入发生变化，两轮 22 项分别一致。显式预热 605.292，随后两次离线同步 332.898、318.368，分别有 6 个 CACHED 步骤，uv 步骤均执行。离线两次最小 318.368、中位 325.633、最大 332.898。

新缓存 ID 隔离了各目标的 uv 空间，未独立检查挂载目录最初是否为空。首轮允许网络，Hybrid 的 NumPy、ONNX Runtime 下载占用明显时间。离线复跑只证明安装所需文件可从挂载获得，整体时间含导出和其他构建步骤，无法精确拆分单个包节省的时间。
