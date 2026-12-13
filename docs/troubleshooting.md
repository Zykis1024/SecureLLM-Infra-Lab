# 运维排障索引

这是一份预防性手册。实际遇到的情况见[开发记录](ai-development-log.md)。先保存脱敏错误项，再做最小恢复。禁止删除不明状态、共享镜像、卷和构建缓存，禁止输出整份环境变量。

|表现|常见原因|检查与判据|恢复与复核|避免|
|---|---|---|---|---|
|1. 找不到程序|命令工具缺失|command -v make 无结果|准备 GNU Make 后核对 make --version|擅改全局配置|
|2. 找不到规则|目录不对|git rev-parse --show-toplevel 与 pwd 不同|切到仓库根运行 make help|在无关目录创建文件|
|3. missing separator|配方缩进|git diff 查看 Tab 是否变空格|只恢复对应 Tab 后 make -n help|全文替换|
|4. 语法不支持|工具实现不同|make --version 对照 GNU 3.81|选择兼容版本运行 make help|强行升级系统|
|5. 解释器缺失|没有 3.12|uv python find 3.12 无结果|准备解释器再 make setup|依赖系统旧版|
|6. uv 缺失|工具未就绪|command -v uv 为空|按开发要求准备后 uv --version|随意执行远程脚本|
|7. 默认依赖不一致|环境漂移|make doctor-python 的 deps 失败|make setup 后 make check|改锁迁就本地|
|8. 增强环境缺失|未装 extra|nemo 或 enhanced 缺项|make setup-nemo 后 make test-nemo|把跳过记为成功|
|9. Desktop 未开启|客户端停止|docker desktop status 显示停止|启动本机 Desktop 后 make doctor-docker|改用远端主机|
|10. Engine 不响应|后端尚未就绪|make doctor-docker 缺 docker|等 Desktop 就绪再试|循环重启|
|11. 上下文异常|选择了其他环境|docker context show 核对本地主机|在确认的本机环境重试预检|探测未知主机|
|12. Compose 不可用|插件缺失|docker compose version 无输出|检查 Desktop 安装后 make compose-validate|自动安装插件|
|13. 正式镜像缺失|新机器|make images 的 available 为假|走 dev-check 或取得原件后 make inspect|伪造历史标签|
|14. 镜像漂移|输入或 ID 改变|matches 为假|对照历史清单，当前源码独立验证|修改历史清单|
|15. 网关启动失败|前置不全|make doctor 核对缺项|补齐条件后 make status 再重试|反复强启|
|16. STARTING|应用初始化|make status 检查启动时间|有限等待后 make health|无限重试|
|17. UNHEALTHY|应用未就绪|make health 核对每个网关|核对镜像和配置再重建复查|关闭探针|
|18. PARTIAL|仅部分成员可用|make status 与预期 profiles 比对|明确归属后 down 再 up-dual|手工拼接项目|
|19. 地址过期|重启后端口变化|make ports 核对当前映射|按新地址重跑 make health|猜测固定端口|
|20. 状态解析失败|文件损坏|make status 返回归属错误|保留记录，人工核对标签及可信备份后复查|直接删记录|
|21. 手动模式冲突|已有不同模式|make status 检查成员|明确结束原模式再启动|同时用两个入口|
|22. HTTP 未通过|端口或进程问题|make health 对照 http_ok 和 health|核对本机映射与进程，复查两项|忽略 HTTP 失败|
|23. 日志为空|窗口无匹配事件|make logs TAIL=100 查计数|确认服务已运行，再用合成测试复查|贴出完整日志|
|24. stats 失败|目标不在运行|make status 看 running|就绪后重试 make stats|用零替代缺失值|
|25. 评测导出失败|空间或路径异常|df -h . 核对空间|保留证据，修正输出条件再 make evaluate|覆盖历史数据|
|26. 卷读写异常|归属或路径问题|核对实验项目名称及挂载|确认本次临时卷后重跑独立评测|批量删除卷|
|27. 验证超时|负载或等待就绪|summary 查看 124 所在步骤|核对残留后单独复测该任务|跳过失败步骤|
|28. 清理失败|资源仍被占用|make status 核对归属和存活对象|解除本项目占用后重试 down|全局清理|
|29. 操作繁忙|另一个进程持锁|等待当前命令结束后重查状态|正常结束所属操作后再试|删除锁目录|
|30. Actions 未通过|平台或依赖差异|核对 PR SHA 和失败步骤|本地复现对应检查后等新 SHA 通过|绕过失败检查|

## Phase 3.7

当前镜像缺失先执行 make doctor-current。历史缺件时保留缺项，切勿改写历史标签。见[恢复指南](docker-recovery.md)。 参见[工作流选择](docker-workflows.md)。

## Linux 与 CI

若本机通过、远程失败，先对照事件与实际检出，再查[分步排障表](ci-troubleshooting.md)。
