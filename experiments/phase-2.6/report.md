# 实验 A · 合成样本决策

每个样本只计算目标阶段。二分类把脱敏与拒绝合并为干预。

## native

有效 60/60，动作正确 50，差异 10。

|预期 / 实际|ALLOW|MASK|BLOCK|
|---|---:|---:|---:|
|ALLOW|20|0|0|
|MASK|0|20|0|
|BLOCK|10|0|10|

分类准确率 83.33%，精确脱敏 100.00%。

## hybrid

有效 60/60，动作正确 60，差异 0。

|预期 / 实际|ALLOW|MASK|BLOCK|
|---|---:|---:|---:|
|ALLOW|20|0|0|
|MASK|0|20|0|
|BLOCK|0|0|20|

分类准确率 100.00%，精确脱敏 100.00%。

## 有效配对结果

|指标|Native|Hybrid|变化（百分点）|
|---|---:|---:|---:|
|Accuracy|83.33%|100.00%|+16.67|
|Macro precision|88.89%|100.00%|+11.11|
|Macro recall|83.33%|100.00%|+16.67|
|Macro F1|82.22%|100.00%|+17.78|
|False positive rate|0.00%|0.00%|+0.00|
|False negative rate|25.00%|0.00%|-25.00|
|Exact masking|100.00%|100.00%|+0.00|

决策变化 10 条，净正确变化 10 条。

![distribution](figures/distribution.svg)

![native](figures/native.svg)

![hybrid](figures/hybrid.svg)

![metrics](figures/metrics.svg)

![masking](figures/masking.svg)

![pairs](figures/pairs.svg)

仅限固定教学标记和虚构字段，无法据此推断真实内容安全表现。
