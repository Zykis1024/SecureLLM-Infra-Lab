# 正式样本结果

- 6 组运行共 916 个字段比较通过。服务每组 4 次主进程观测，评测每组 6 次配置核验，仅独立 Hybrid 作业采样进程。没有把未采集的进程字段计入分母。
- Native 两轮 44/44，Hybrid 两轮 48/48。两组各自匹配宿主，组间规范化结果也一致。每组每服务另有五种预期启动失败，重启后本地限流状态重置，服务关闭后端口释放。
- Evaluation 每组 6 项作业退出码均为 0，两轮各 60 条合成样本 × 两种模式，组间 240/240 一致。Native 业务标签 50/60，Hybrid 60/60。未捕获批任务有效 stats，未将空值视作零。
- 三份 CycloneDX 1.6 通过官方 JSON Schema 验证，组件数依次为 122、174、174。用临时环境的 jsonschema 4.25.1、Draft7Validator、FormatChecker 和本地引用表验证 [1.6 Schema](https://github.com/CycloneDX/specification/tree/1.6/schema) 中的 bom-1.6、spdx 和 jsf-0.82。没有更改项目依赖。
- 全部运行通过所有权清理断言。原始本机输出留在 Git 忽略目录。这里不保存完整环境、身份、原始请求或整份 inspect。
