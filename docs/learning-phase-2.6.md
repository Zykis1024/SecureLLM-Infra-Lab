# Phase 2.6 · 从一条消息到一张成绩表

建议先看 [POL-IN-006 的对照记录](../experiments/phase-2.6/comparison.csv)，再对照[原生观测](../experiments/phase-2.6/native/results.jsonl)和[混合观测](../experiments/phase-2.6/hybrid/results.jsonl)。按 ID 查找即可。该例在原生模式符合实现契约，但公共标签要求拒绝。混合模式先通过原生检查，再触发教学标记，模型未执行。

## 面试复盘 32 问

下表的文件均位于 [evaluation](../evaluation/) 下，另有标注的除外。回答时用实际计数说明边界。

|问题|通俗理解|专业定义|项目例子与代码位置|面试回答建议|
|---|---|---|---|---|
|1 为什么评测|检查处理是否符合期望|用固定标签量化行为|metrics.py score，原生 50/60|先说明评测对象和适用范围|
|2 测试通过等于准确吗|程序按设计运行仍有覆盖差异|契约满足率和公共标签命中率分开|runner.py inspect_response，原生契约 60/60|举 POL-IN-006|
|3 Ground Truth 是什么|先写好的参考答案|独立于观测的预期标签|dataset.py Case.expected_action|说明统一标签如何形成|
|4 什么是合成集|人为设计的例题|按规范构造的非真实业务记录|dataset.py validate，六层各十条|承认分布受设计影响|
|5 混淆矩阵怎么看|哪种动作被错当成哪种|真实类别与预测类别的交叉计数|metrics.py score，BLOCK 行 ALLOW 列为 10|先说清行列|
|6 TP FP TN FN 是什么|命中、误判、正确排除、遗漏|按正负真值和预测交叉分组|metrics.py binary，原生干预依次 30、0、20、10|先定义正类|
|7 Accuracy|全部题答对多少|正确数除以有效数|metrics.py score，50/60|同时给出覆盖率|
|8 Precision|报出的有多少正确|TP 除以 TP+FP|metrics.py binary，原生 ALLOW 为 20/30|说明看的是预测列|
|9 Recall|该找出的找到了多少|TP 除以 TP+FN|metrics.py binary，原生 BLOCK 为 10/20|说明看的是标签行|
|10 F1|兼顾精确和召回|二者调和平均|metrics.py binary，原生 BLOCK 为 2/3|用四格计数推导|
|11 误报率|正常内容被干预多少|FP 除以负例总数|metrics.py binary，0/20|交代只有 20 条普通内容|
|12 漏报率|应该处理却没有处理多少|FN 除以正例总数|metrics.py binary，原生干预 10/40|与拒绝类遗漏 10/20 区分|
|13 准确率够吗|总分会遮住弱项|总体正确数受类别比例影响|metrics.py score，83.33% 与拒绝召回 50%|给分项矩阵|
|14 多分类怎么评|三种动作分别看|每类对其余类的一对多评价|metrics.py per_label，三张四格表|明确动作互斥|
|15 Macro 是什么|每类一票|有定义类别等权平均|metrics.py score，宏 F1 82.22%|说明零分母处理|
|16 Weighted 是什么|按每类例数给权重|支持数加权后归一|metrics.py score，每类 20 条|解释本次与宏平均相等的原因|
|17 为什么区分脱敏与拒绝|改写与丢弃影响体验不同|干预二分类合并了两种代价|metrics.py intervention，MASK 判 BLOCK 仍为干预|同时报精确脱敏|
|18 怎样判断脱敏正确|该改的改，其余保留|完整参考串及角色次序匹配|runner.py inspect_response，SEN-IN-006 保留历史消息|谈换行和多字段|
|19 什么是配对|同一道题比较两次|按唯一 ID 关联两种条件|metrics.py compare，50 同对、10 新增|给出新增和退步数|
|20 控制变量是什么|一次只改计划因素|固定数据、运行条件和后端|__main__.py conditions，增强环境切换模式|说明默认环境仅作旁证|
|21 如何复现|换一次运行得到同样答案|不同运行 ID 的稳定字段相等|__main__.py reproduce，两轮相同|列可变时间与不变决策|
|22 为什么冻结|防止看分后改题|执行前版本化数据与标签|dataset.py load，87639e7|讲清变更需另建版本|
|23 如何避免标签受结果影响|先写答案再跑程序|标签生成与预测分离|dataset.py Case，公共标签与模式契约|说明由 AI 辅助且未独立复核|
|24 SHA-256 有什么用|确认文件字节是否变化|对原始字节计算固定长度摘要|dataset.py sha，数据、策略和锁文件|摘要不保证标注质量|
|25 Wilson 区间是什么|展示小样本比例的不确定性|二项比例的得分区间|metrics.py wilson，60/60 下界约 93.98%|说明独立同分布假设不满足|
|26 为什么不能外推|例题和实际流量分布不同|定向抽样存在选择偏差|dataset.py validate，各类固定三分之一|不推断线上发生率|
|27 NeMo 增量如何解释|新增两种标记覆盖十条题|有效配对准确率差|metrics.py compare，+16.67 个百分点|不声称语义提升|
|28 SDK 等于模型吗|检查工具可以只跑规则|IORails 配置没有生成模型|app/security/nemo.py Markers.config，models 为空|明确 Mock 与 SDK 的职责|
|29 ASGI 与 HTTP 有何差别|进程内调用与真实端口|ASGITransport 和回环套接字路径不同|runner.py run 与 tests/live_evaluation.py，24 次回环|不能据此报告吞吐|
|30 为什么保留无效结果|服务出错也要交代|状态与分类标签正交|runner.py run，超时动作置空|给计划数、有效数和错误类型|
|31 如何接入 CI|提交后自动核验|依赖锁定、退出码和结果归档|__main__.py main，4 代表不完整，5 代表契约或复验问题|Phase 4 再接入两套环境|
|32 怎样接真实模型|把固定回复换成真实生成|固定后端版本和生成参数并分层重复观测|app/adapters.py ModelAdapter，当前仅 Mock|Phase 7 需另行处理非确定性与标注质量|
