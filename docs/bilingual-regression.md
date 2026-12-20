# Bilingual native policy regression

Run `python -m evaluation.bilingual` in the project environment. It reads the
configured native policy, prints a text-free aggregate report and returns
nonzero on action, transformed content or ordered rule ID mismatch.
`python -m pytest tests/test_bilingual.py` compares the complete report
against the [frozen reference](../experiments/bilingual/native.json).
No model calls, user traffic or real identifiers are needed.

Each language and stage has a development context and five held-out contexts.
The same ten scenario families and five boundary styles produce 200 development
and 1,000 holdout records. Email domains and ID prefixes are synthetic. The
manifest digest covers every input, literal label and replacement. Tests check
uniqueness and disjoint text across splits. The output includes only counts,
case keys, policy version and a digest. A failing fixture can be regenerated
locally by its key. Keep the reference fixed when evaluating a proposed change.

| Holdout per language and stage | Expected | Exact |
|---|---:|---:|
| Allow including near matches | 100 | 100 |
| Mask including repeated and mixed fields | 100 | 100 |
| Block including priority over masking | 50 | 50 |

Disabling one entire stage in memory produces 300 misses. Changing only
the replacement token for output email rules produces 100 exact-content
errors despite unchanged action labels. These negative controls run in
tests and never alter the deployed policy.

This is a deterministic contract suite with AI-assisted synthetic labels.
Contexts are held out, but rule families and templates are shared. Counts
are correlated. Do not infer real-world detection rates, multilingual model
quality or protection against general sensitive content. NeMo and the
versioned end-to-end evaluation remain separate.
