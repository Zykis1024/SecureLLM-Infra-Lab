# Paired intent controls

Run `python -m evaluation.context` offline. This experiment annotates
synthetic six-digit pickup secrets versus ordinary reference numbers.
Development uses four pairs. The separate evaluation uses fourteen
Chinese and English pairs across single and follow-up turns. Both stages
reuse the pairs, so the 56 decisions are correlated. The digest of the
evaluation annotations is
`12b95c123782232af8f4df10c88d45140d762f30b56bee8d7522b1c0c4d0420d`.
Read the error keys, including the stage and private bit, before changing a rule.

| Mode | TP | FP | FN | TN | Exact pairs / 28 |
|---|---:|---:|---:|---:|---:|
| Current demo policy | 0 | 0 | 28 | 28 | 0 |
| Replace all six digits | 28 | 28 | 0 | 0 | 0 |
| Context cue | 22 | 4 | 6 | 24 | 18 |

The native policy has no pickup-code rule. The experimental cue uses
history as well as the current message. It over-masks warnings and misses
implicit requests. It has no access to production traffic and no deployment
hook. Output-stage history is supplied by the harness. The latency includes
the native stage and optional transformation, excluding inference.
Intervals in paired summaries are descriptive, with repeated examples across
stages. These hand-authored controls cannot estimate real-world accuracy.
