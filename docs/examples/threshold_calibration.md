# Event-match threshold calibration

Dataset `v2` (writer: template), 9 same-event pairs (should merge), 9 near-miss pairs and 945 other same-family pairs (must not merge). Each pair's draft chunks are built with the processor's own steps; a pair merges when `link.choose_event` accepts it (similarity at or above the threshold, a shared person, years within 2).

| Similarity | min | median | max |
|---|---|---|---|
| same-event | 0.907 | 0.947 | 0.954 |
| near-miss | 0.892 | 0.945 | 0.983 |
| other pairs | 0.731 | 0.852 | 0.928 |

| Threshold | Merged (of same-event) | False merges: near-miss | False merges: other | Precision | Recall |
|---|---|---|---|---|---|
| 0.85 | 9 / 9 | 9 | 93 | 0.08 | 1.00 |
| 0.86 | 9 / 9 | 9 | 71 | 0.10 | 1.00 |
| 0.87 | 9 / 9 | 9 | 49 | 0.13 | 1.00 |
| 0.88 | 9 / 9 | 9 | 33 | 0.18 | 1.00 |
| 0.89 | 9 / 9 | 9 | 11 | 0.31 | 1.00 |
| 0.90 | 9 / 9 | 8 | 6 | 0.39 | 1.00 |
| 0.91 | 8 / 9 | 8 | 2 | 0.44 | 0.89 |
| 0.92 | 8 / 9 | 8 | 0 | 0.50 | 0.89 |
| 0.93 | 7 / 9 | 7 | 0 | 0.50 | 0.78 |
| 0.94 (current) | 6 / 9 | 5 | 0 | 0.55 | 0.67 |
| 0.95 | 3 / 9 | 3 | 0 | 0.50 | 0.33 |
| 0.96 | 0 / 9 | 1 | 0 | 0.00 | 0.00 |
| 0.97 | 0 / 9 | 1 | 0 | 0.00 | 0.00 |
| 0.98 | 0 / 9 | 1 | 0 | 0.00 | 0.00 |
| 0.99 | 0 / 9 | 0 | 0 | 1.00 | 0.00 |

## Recommendation

**No threshold separates the pairs**: every threshold that still merges a same-event pair also merges at least one pair that must stay apart. The best balance (F1 0.64) is at **0.92**: 8 of 9 same-event pairs merged, 8 near-miss and 0 other false merges. Similarity alone cannot tell a near-miss from the same event when the text is this alike, and the date rule (years within 2) lets near-misses through by design. Options to discuss: a tighter date rule when both dates are year-precise or better, or requiring the same place. Current setting: 0.94.

This report does not change `EVENT_MATCH_THRESHOLD`. Mock-mode text is templated, so the numbers move once the dataset is written by gpt-5-mini; re-run this script then.
