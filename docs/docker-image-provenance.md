# 如何知道运行的是哪一份代码

[release.py](../scripts/ops/release.py) 在本检出的 artifacts/phase-3.7/current.json 写入三镜像清单。本地记录与 Docker Desktop 引擎共同构成运行前提。清单是本机校验依据，没有外部签名或远程证明。

|字段|回答的问题|校验|
|---|---|---|
|source_commit / source_tree|哪个版本和完整文件树|Git HEAD 与树对象，工作区需干净|
|inputs / inputs_digest|哪些文件真正参与某个目标构建|逐文件 SHA-256 后对规范化清单求摘要，构建时从提交中取字节|
|dockerfile_sha256 / lock_sha256|构建规则和依赖是否变化|按文件原始字节计算|
|compose_sha256 / runtime_policy_sha256|运行约束是否匹配|再读当前文件|
|versioned_reference|引擎应使用哪个引用|角色、提交前缀、发布批次 UUID 共同限定|
|image_id|当前本地镜像对象是谁|查询完整 ID，再核对平台及项目、角色、输入和修订标签|
|files_sha256|运行时探针所读必要文件是否一致|按实际文件摘要计算|
|dependencies_sha256|解释器及 Python 和 dpkg 清单是否一致|对有序投影求摘要|

镜像标签可以移动。Docker 本地 Image ID 通常标识配置对象。OCI 清单摘要针对清单字节，RepoDigest 表示具名仓库的内容摘要引用。这里使用本地 buildx --load，不发布镜像，不把本地 ID 填进缺失的 Registry Digest 字段。

## 版本转换

`make build-current` 将源码逐项放入独立构建目录，通过临时标签构建，核验完整标签和镜像内容后再发布本地清单。清单使用同目录原子替换。若中途某个目标失败，则尝试回收已创建的本批标签。明确持有手动项目时禁止切换。已有清单及三份镜像均匹配才可复用。

Git 文档变更可能保留相同输入摘要。当前实现选择严格绑定 HEAD、树和输入条件，因此提交变更后会重新构建并利用缓存，即使业务文件未改。历史标签和历史归档不参与当前标签回收。精确复现历史实验时使用[原始清单](../experiments/phase-3.3/build-manifest.json)。
