# Event-match threshold calibration

Dataset `v2` (writer: llm), 9 same-event pairs (should merge), 9 near-miss pairs and 945 other same-family pairs (must not merge). Each pair's draft chunks are built with the processor's own steps; a pair merges when `link.choose_event` accepts it (similarity at or above the threshold, a shared person, years within 2).

| Similarity | min | median | max |
|---|---|---|---|
| same-event | 0.864 | 0.950 | 0.974 |
| near-miss | 0.897 | 0.918 | 0.962 |
| other pairs | 0.718 | 0.837 | 0.936 |

| Threshold | Same-event merged | False merges: near-miss | False merges: other | Precision | Recall |
|---|---|---|---|---|---|
| 0.85 | 9 / 9 | 9 | 60 | 0.12 | 1.00 |
| 0.86 | 9 / 9 | 9 | 43 | 0.15 | 1.00 |
| 0.87 | 8 / 9 | 9 | 30 | 0.17 | 0.89 |
| 0.88 | 8 / 9 | 9 | 15 | 0.25 | 0.89 |
| 0.89 | 6 / 9 | 9 | 8 | 0.26 | 0.67 |
| 0.90 | 6 / 9 | 8 | 4 | 0.33 | 0.67 |
| 0.91 | 6 / 9 | 6 | 1 | 0.46 | 0.67 |
| 0.92 | 6 / 9 | 4 | 0 | 0.60 | 0.67 |
| 0.93 | 6 / 9 | 3 | 0 | 0.67 | 0.67 |
| 0.94 (current) | 6 / 9 | 3 | 0 | 0.67 | 0.67 |
| 0.95 | 5 / 9 | 2 | 0 | 0.71 | 0.56 |
| 0.96 | 1 / 9 | 1 | 0 | 0.50 | 0.11 |
| 0.97 | 1 / 9 | 0 | 0 | 1.00 | 0.11 |
| 0.98 | 0 / 9 | 0 | 0 | 1.00 | 0.00 |
| 0.99 | 0 / 9 | 0 | 0 | 1.00 | 0.00 |

## What if the date rule were stricter? (at 0.94, analysis only)

| Date rule | Same-event merged | Near-miss false merges | Other false merges |
|---|---|---|---|
| years within 2 (current) | 6 / 9 | 3 / 9 | 0 |
| within 1 if precise | 6 / 9 | 1 / 9 | 0 |
| same year if precise | 5 / 9 | 1 / 9 | 0 |

## Recommendation

**No usable threshold separates the pairs**: every threshold that merges at least half of the same-event pairs also merges a pair that must stay apart. The best balance (F1 0.67) is at **0.94**: 6 of 9 same-event pairs merged, 3 near-miss and 0 other false merges. Similarity alone cannot tell a near-miss from the same event when the text is this alike, and the date rule (years within 2) lets near-misses through by design. Options to discuss: a tighter date rule when both dates are year-precise or better, or requiring the same place. Current setting: 0.94.

This report does not change `EVENT_MATCH_THRESHOLD`. The processor steps run in mock mode here: extraction is built from the family's notes and the scene line is a stub, so a real-model processor run would give somewhat different chunk text.
