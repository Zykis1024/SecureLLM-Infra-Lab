# 从干净克隆启动双网关

## 准备

需要有权读取该私有仓库、Git、GNU Make、Bash、uv、已经可用的 Python 3.12 和本地 Apple Silicon Docker Desktop。第一次获取依赖或基础镜像需要相应来源可达。若无 3.12，先按开发环境说明准备。命令从仓库根目录运行，避免同时修改文件、切换分支或更新虚拟环境。

```bash
git clone https://github.com/Zykis1024/SecureLLM-Infra-Lab.git
cd SecureLLM-Infra-Lab
git status --short
make help
make setup-all
make doctor-python
make verify-fast
```

预期工作树干净，双环境均可用。测试使用独立本地 Git clone，未向另一个账号推送。上方 HTTPS URL 是获授权成员的获取方式。请勿把访问令牌写入 URL。

## 构建与启动

开启 Desktop 并等待引擎就绪。无需把历史项目镜像或其他检出的 artifacts 复制进来。

```bash
make build-current
make doctor-current
make up-current-dual
make status
make ports
make health
make logs TAIL=30
make stats
make down
```

build-current 显示 BUILT 或 REUSED。doctor-current 必须在构建之后执行。两台网关应有不同的回环地址。查询 make ports 给出的 /health 或 /docs，禁止向 Mock 提交真实数据。启动器仅生成临时合成身份，不提供可复制的聊天密钥。

仅需单模式时，用 make up-current-native 或 make up-current-hybrid 替换双网关启动命令。切换前先 down。重启或重建后重新查询映射。

## 验收和回收

```bash
make verify-current
make verify-reproducibility
```

需要一次完成两类验证时，直接选 make verify-final，避免重复。验收也会自动运行独立 Compose 项目。完成后查看 Evidence 指向的本地 JSON，确认没有失败、跳过、不可用或清理异常。需要释放本检出创建的当前标签时执行 make down 后再 make clean-current。下一次运行需重新构建。

[工作流选择](docker-workflows.md) · [排障](docker-recovery.md) · [实验限制](docker-build-reproducibility.md)
