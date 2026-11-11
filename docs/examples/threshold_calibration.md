# Event-match threshold calibration

Dataset `v2` (writer: llm), 9 same-event pairs (should merge), 9 near-miss pairs and 945 other same-family pairs (must not merge). Each pair's draft chunks are built with the processor's own steps; a pair merges when `link.choose_event` accepts it (similarity at or above the threshold, a shared person, compatible dates: within 1 year when both dates are a year or finer, else within 2).

| Similarity | min | median | max |
|---|---|---|---|
| same-event | 0.864 | 0.950 | 0.974 |
| near-miss | 0.897 | 0.918 | 0.962 |
| other pairs | 0.718 | 0.837 | 0.936 |

| Threshold | Same-event merged | False merges: near-miss | False merges: other | Precision | Recall |
|---|---|---|---|---|---|
| 0.85 | 9 / 9 | 1 | 50 | 0.15 | 1.00 |
| 0.86 | 9 / 9 | 1 | 36 | 0.20 | 1.00 |
| 0.87 | 8 / 9 | 1 | 26 | 0.23 | 0.89 |
| 0.88 | 8 / 9 | 1 | 14 | 0.35 | 0.89 |
| 0.89 | 6 / 9 | 1 | 8 | 0.40 | 0.67 |
| 0.90 | 6 / 9 | 1 | 4 | 0.55 | 0.67 |
| 0.91 | 6 / 9 | 1 | 1 | 0.75 | 0.67 |
| 0.92 | 6 / 9 | 1 | 0 | 0.86 | 0.67 |
| 0.93 | 6 / 9 | 1 | 0 | 0.86 | 0.67 |
| 0.94 (current) | 6 / 9 | 1 | 0 | 0.86 | 0.67 |
| 0.95 | 5 / 9 | 0 | 0 | 1.00 | 0.56 |
| 0.96 | 1 / 9 | 0 | 0 | 1.00 | 0.11 |
| 0.97 | 1 / 9 | 0 | 0 | 1.00 | 0.11 |
| 0.98 | 0 / 9 | 0 | 0 | 1.00 | 0.00 |
| 0.99 | 0 / 9 | 0 | 0 | 1.00 | 0.00 |

## Date rules compared (at 0.94)

| Date rule | Same-event merged | Near-miss false merges | Other false merges |
|---|---|---|---|
| years within 2 (before M3) | 6 / 9 | 3 / 9 | 0 |
| within 1 if precise (current) | 6 / 9 | 1 / 9 | 0 |
| same year if precise | 5 / 9 | 1 / 9 | 0 |

## Recommendation

The lowest threshold with no false merge and the highest recall is **0.95** (recall 0.56). Current setting: 0.94.

This report does not change `EVENT_MATCH_THRESHOLD`. The processor steps run in mock mode here: extraction is built from the family's notes and the scene line is a stub, so a real-model processor run would give somewhat different chunk text.
