# Benchmark results

25 questions · generator = MODEL_STRONG (`lab-gemma3:4b-ctx8192`) · judge = same model, judge cost excluded

prices (USD per 1M tokens in / out, as recorded per row): strong 0 / 0 · fast 0 / 0

| system | accuracy | gold-page recall | latency (s) | LLM calls | tokens in / out | cost / q (USD) | errors |
|---|---|---|---|---|---|---|---|
| closed_book | 50% | 0% | 15.40 | 1.0 | 55 / 75 | 0.0000 | 0 |
| flat | 96% | 93% | 58.53 | 1.0 | 1065 / 115 | 0.0000 | 0 |
| agentic | 92% | 92% | 130.10 | 2.2 | 1987 / 158 | 0.0000 | 0 |
| wiki | 84% | 100% | 36.33 | 1.0 | 1361 / 63 | 0.0000 | 0 |
| graph | 90% | 93% | 66.28 | 1.0 | 2597 / 103 | 0.0000 | 0 |
| hybrid | 96% | 98% | 46.54 | 1.0 | 2698 / 98 | 0.0000 | 0 |

## Accuracy by question type

| type | closed_book | flat | agentic | wiki | graph | hybrid |
|---|---|---|---|---|---|---|
| aggregation (n=2) | 25% | 100% | 100% | 100% | 100% | 100% |
| conflict (n=1) | 0% | 100% | 0% | 50% | 50% | 100% |
| cross_component (n=3) | 50% | 67% | 67% | 67% | 67% | 100% |
| multi_hop (n=4) | 50% | 100% | 100% | 100% | 100% | 100% |
| single_hop (n=13) | 65% | 100% | 100% | 81% | 92% | 92% |
| unanswerable (n=2) | 0% | 100% | 100% | 100% | 100% | 100% |

## One-off indexing cost

| index | LLM calls | tokens in / out | LLM time (s) | cost (USD) |
|---|---|---|---|---|
| wiki | 131 | 200349 / 36386 | 938.1 | 0.0 |
| graph | 110 | 148963 / 46684 | 612.1 | 0.0 |

## Per-question scores

| id | type | closed_book | flat | agentic | wiki | graph | hybrid |
|---|---|---|---|---|---|---|---|
| q01 | single_hop | 1.0 | 1.0 | 1.0 | 0.5 | 1.0 | 1.0 |
| q02 | single_hop | 1.0 | 1.0 | 1.0 | 0.5 | 1.0 | 1.0 |
| q03 | single_hop | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q04 | single_hop | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q05 | single_hop | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q06 | multi_hop | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q07 | aggregation | 0.5 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q08 | single_hop | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q09 | cross_component | 0.5 | 1.0 | 1.0 | 0.5 | 1.0 | 1.0 |
| q10 | cross_component | 1.0 | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q11 | conflict | 0.0 | 1.0 | 0.0 | 0.5 | 0.5 | 1.0 |
| q12 | single_hop | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 0.5 |
| q13 | single_hop | 0.5 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q14 | cross_component | 0.0 | 1.0 | 0.0 | 0.5 | 0.0 | 1.0 |
| q15 | single_hop | 0.5 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q16 | single_hop | 0.5 | 1.0 | 1.0 | 0.5 | 1.0 | 1.0 |
| q17 | multi_hop | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q18 | multi_hop | 0.5 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q19 | single_hop | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q20 | single_hop | 0.5 | 1.0 | 1.0 | 0.5 | 0.5 | 0.5 |
| q21 | aggregation | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q22 | single_hop | 0.5 | 1.0 | 1.0 | 0.5 | 0.5 | 1.0 |
| q23 | multi_hop | 0.5 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q24 | unanswerable | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| q25 | unanswerable | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |

Prices come from PRICE_* in .env at run time (placeholders unless you set them); indexing cost is priced when the index is built. Latency = max(wall time, recorded LLM time): cache hits replay the original call latency.
