# 可复现到哪一层

从干净树执行 `./scripts/docker/verify-reproducibility.sh all`。对每个目标从同一次提取的上下文做两次 --no-cache 和 --load，固定 linux/arm64、基础摘要、uv、锁与 SOURCE_DATE_EPOCH。保留两个临时引用，分别执行断网检查、真实服务对照或完整评测。比较结果入档后才清理临时引用。基础镜像仍然可用，安装步骤允许下载。

## 标识的范围

标签是可重新指向的引用。镜像 ID 按当前引擎的 inspect 结果记录。Registry 的 Manifest 引用配置对象与有序层，平台索引还可指向多个 Manifest。RootFS.Layers 里的 DiffID 描述未压缩层，与仓库中传输对象的摘要用途不同。配置对象还包含根文件系统和历史等信息。单独对 inspect 的 Config 字段做排序 JSON 哈希，只能验证这些运行配置字段。没有导出完整 OCI 包或向 Registry 发布，未核对完整 Config 对象与 Manifest 的远程摘要。

[构建来源](../experiments/phase-3.3/build-manifest.json)保存文件相对路径与内容的 SHA-256，输入总摘要由映射确定性序列化后再哈希。OCI 标签包含来源、真实提交、版本和目标，附加标签保存输入摘要。只改注释的临时副本使用父提交与实验标签。评测来源记录由提交、锁和输入生成，单列摘要。复建源 3684496 与交付源 dba0d22 的差别只有基准脚本。最终 main 通过输入清单联系到正式镜像，不能把 merge SHA 写作已构建镜像的 revision。

## 两轮比较

|目标|两次构建 ms|应用、包、行为、输入与 Config 字段|DiffID 差异位置，从 1 开始|Image ID|
|---|---|---|---|---|
|Native|1842.781 / 1660.208|相同|6–8|不同|
|Hybrid|28786.782 / 82617.597|相同|6–8|不同|
|Evaluation|58516.673 / 23732.115|相同|6–12|不同|

[两次原值](../experiments/phase-3.3/reproducibility.json)与[补充文件观测](../experiments/phase-3.3/venv-observations.json)以镜像 ID 关联。三对镜像的 Created、标签摘要、history 中的 CreatedBy 序列摘要、Python 链接和抽查文件哈希相同。抽查 pyvenv.cfg、bin/uvicorn 和各分发包的 RECORD，分别为 17、69、69 个文件。各次 .venv 下 pyc 数为 0。

三对 .venv 目录修改时间都不同。即使内容相同，文件系统时间等元数据仍可影响层。固定提交时刻没有统一所有文件时间，差异从应用复制层起出现，未证明某一个因素能解释所有不同。未单独对比 provenance、导出 tar 头或不同存储后端。后续可独立控制时间再比较。当前结论限于输入、依赖、应用与行为及抽查的配置字段相同，未实现字节级复现。
