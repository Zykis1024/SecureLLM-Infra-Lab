# 三个交付目标共用一份 Dockerfile

从干净提交执行 `./scripts/docker/build-images.sh all`，也可以将 all 换成 native、hybrid 或 evaluation。先按 [Docker 验证手册](docker-validation.md) 准备本机和两套 Python 测试环境。每个目标独立构建，只有实测通过的候选镜像才更新对应的本地别名。

|阶段|产物与使用者|
|---|---|
|uv-tool|固定摘要的 Astral 0.13.1 镜像，只给 builder 提供 /uv|
|python-base|固定摘要的 Python Slim Bookworm，所有阶段的解释器和运行库基准|
|builder|导入 uv、项目清单及锁，声明平台缓存参数|
|native-builder|只安装默认生产依赖|
|hybrid-builder|增加 nemo extra|
|evaluation-builder|同时选择 nemo extra 与 evaluation 组|
|runtime|把 app 和 config 放入 /app，运行 UID/GID 65532，主目录 /tmp|
|gateway|增加 8000/tcp、容器内回环健康探针及一个 Uvicorn Worker|
|native、hybrid|分别从对应 Builder 复制虚拟环境，设置各自的默认模式|
|evaluation|继承 runtime，加入评测源码、数据集、锁及生成的构建记录，直接执行 CLI|

`COPY --from` 只取 /app/.venv，保持路径不变。构建与运行阶段使用同一基础镜像，避免解释器符号链接、脚本首行和二进制模块无法匹配。每个 builder 执行 `uv pip check --python .venv/bin/python`。断网探测再导入关键包，服务侧用实际 HTTP 验收，避免把依赖声明正确当成动态库全部可用。

[Docker 多阶段构建](https://docs.docker.com/build/building/multi-stage/)允许 BuildKit 根据 --target 只执行相关阶段。脚本保留显式 --target 和 --platform linux/arm64，使用 --load 加载本机引擎。Dockerfile 最后一个目标仍为 native。批处理构建还需要脚本生成的来源记录，应使用脚本入口。

## 上下文与交付

[images.py](../scripts/docker/images.py) 先检查工作树、普通文件与路径，再从 Git 对象读取提交中的字节。忽略文件里临时出现的同名 Python 文件无法冒充提交内容。服务目标只使用 Dockerfile、忽略清单、项目元数据与锁、app Python 和两份配置。评测目标增加 evaluation Python、两份数据文件及单独生成的 build-source.json。[.dockerignore](../.dockerignore) 再次过滤输入。

共享实现保留 Phase 3.2 的三个 Native Shell 入口。临时镜像使用唯一 trial 标签，正式标签携带 12 位提交前缀，通过完整 revision 和输入摘要验证。当对应版本标签已经存在，保留已验收版本，并在 ID 不同时复核旧版本。上一个 Native 版本的固定标签仍可追溯。[复建方法](docker-reproducibility.md)说明如何解释镜像差异。
