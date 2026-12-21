# 第三方材料与许可核对 · Third-party review

本页记录依赖来源和待审核事项。项目自有材料采用 [Apache-2.0](LICENSE)。第三方项目、标识与外部服务保留各自的权利和条款。清单只反映当前取样环境及锁文件的声明，不替代发行包中的许可证、版权声明、NOTICE 或法律复核。项目引用某个工具也不表示将其随源码分发。

## Python 依赖

[锁文件](uv.lock)排除项目自身后有 **74 个第三方包**。完整列表见 [CSV](docs/release/python-packages.csv)。下表列出直接依赖，许可栏抄录本机元数据的短字段。

|用途|包及锁定版本|元数据声明|
|---|---|---|
|HTTP 框架与校验|FastAPI 0.165.2、Pydantic 2.14.4|MIT|
|配置|PyYAML 6.0.4|MIT|
|调用、评测、测试|HTTPX 0.29.0|BSD-3-Clause|
|共享配额客户端|redis 7.4.1|MIT|
|服务进程|Uvicorn 0.56.0|BSD-3-Clause|
|可选 Hybrid|NeMo Guardrails 0.25.0|Apache-2.0|
|开发|AnyIO 4.16.0、pytest 9.2.0、Ruff 0.17.7|MIT|

CSV 的 direct_groups 区分运行、评测、可选扩展、开发和传递依赖。license_files 为匹配 LICENSE、LICENCE、COPYING 或 NOTICE 文件名的数量。未匹配可能源于打包方式。Classifier 的 BSD 等泛称不能直接转为特定 SPDX 版本。所有条目仍需对实际要分发的材料复核。

- `py-rust-stemmers 0.1.8` 缺少简短的结构化声明。已在本机发行包的 LICENSE 中核见 MIT License 标题，文件 SHA-256 为 `f79ad92c0936186de30f349d55f5e4162845793661e5f8b4d07e8734a92fed6a`。保留人工复核标记。
- `loguru`、`tokenizers` 在所查安装元数据中未列出匹配许可文件。再分发前从对应版本上游核查并保留适用文本。
- 对 `colorama` 和 `win32-setctime` 使用 uv.lock 中指定的 wheel，在内存校验长度和摘要后读取元数据。本机没有为此安装 Windows 依赖。首次 colorama 下载字节与锁不符，已拒收。重新获取的文件通过核验，锁文件未修改。

### 源码首版的复核记录

本次仅准备项目源码，依赖通过锁文件引用。对下列三个元数据异常项，逐项核对 `uv.lock` 的源码包长度和 SHA-256，并在内存里读取声明。原 CSV 保留安装环境的实测字段，零个匹配文件不等于没有许可证。

| 版本 | 复核依据 | 许可文本 SHA-256 |
| --- | --- | --- |
| loguru 0.7.3 | 源码包 pyproject.toml 标注 MIT，另核对 [0.7.3 的 LICENSE](https://github.com/Delgan/loguru/blob/0.7.3/LICENSE) | `b35d026cc7aca9d5859a02eb87ddf7a386a24c986838651bd1f283f94e003327` |
| py-rust-stemmers 0.1.8 | 源码包 LICENSE 标注 MIT，和安装包中记录的文件一致 | `f79ad92c0936186de30f349d55f5e4162845793661e5f8b4d07e8734a92fed6a` |
| tokenizers 0.23.3 | 源码包 tokenizers/Cargo.toml 标注 Apache-2.0，核对 tokenizers/LICENSE | `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4` |

如果后续把依赖、镜像层或二进制文件纳入分发，须对实际分发件另做清单并保留适用的许可证、版权和 NOTICE。本次未将第三方实现打包进源码发行候选，也没有替第三方重新授权。

### 重新生成

从根目录完成 `make setup-all`。默认命令仅检查本机，缺少的包标作 missing-distribution。加 `--include-windows` 会通过 curl 获取上述两个固定文件，需要访问 PyPI。先比较结果，审核后再替换跟踪文件。

```bash
mkdir -p artifacts/review
.venv-nemo/bin/python -B docs/release/inventory.py --include-windows > artifacts/review/python-packages.csv
diff -u docs/release/python-packages.csv artifacts/review/python-packages.csv
```

## 非 Python 材料

|材料|实际来源|发布前核对|
|---|---|---|
|运行与构建基础镜像|[Dockerfile](Dockerfile) 的 Python slim Bookworm、uv 工具镜像|区分构建阶段与最终层，按发布摘要生成三个目标的物料清单和许可附件。[历史 SBOM](experiments/phase-3.7/sbom/)仅作方法参考|
|构建与交付工具|[BuildKit](scripts/ops/cache_ci.py)、[回环 Registry](scripts/ops/registry.py)、[GitHub Actions](.github/workflows/ci.yml)|标注版本与来源，区分工作流调用和随包分发。单独审阅执行器、Docker Desktop 使用条件|
|本地编排|[kind 和节点镜像](scripts/ops/kind_lab.py)、[Helm、Metrics Server、Traefik](scripts/ops/cluster_addons.py)、kubectl|保留官方下载与摘要，逐项核对二进制及镜像的适用声明。归档不带本机工具缓存|
|可观测性|[Prometheus 与 Grafana](deploy/observability/compose.yaml)|按实际镜像摘要、修改情况与分发方式审核，区分自写配置与第三方程序|
|云端模型|[DeepSeek HTTP 适配器](app/deepseek.py)|独立核查服务条款、数据去向和费用。源码未附模型权重或供应商密钥|
|数据、图示和文档|[合成样本](datasets/security/v1/README.md)、[演示生成器](docs/demo/report.py)、[AI 使用记录](docs/ai-development-log.md)|核对样本、截图、引用及贡献来源。第三方名称仅用于识别依赖|

对外发布前按[审批清单](docs/release/README.md)冻结范围，并据此确定需要附带哪些许可、声明、源代码和其他材料。
