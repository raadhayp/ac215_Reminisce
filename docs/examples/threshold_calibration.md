# Event-match threshold calibration

Dataset `v2` (writer: llm), 9 same-event pairs (should merge), 9 near-miss pairs and 945 other same-family pairs (must not merge). Each pair's draft chunks are built with the processor's own steps. A pair merges when `link.choose_event` accepts it: similarity at or above the threshold, a shared person, and compatible dates (within 1 year when both dates are a year or finer, else within 2).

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

## What this means

- **Similarity alone cannot separate the two groups.** Same-event pairs score 0.864-0.974 and near-miss pairs 0.897-0.962: the ranges overlap, so any threshold either misses duplicates or merges near-misses.
- **A false merge is worse than a missed one.** A wrong merge mixes two memories' facts into one event (and can raise conflicts between facts that never disagreed); a missed link only leaves two events that a family can join later. So the threshold stays at 0.94, where ordinary pairs never merge, and dates do the separating.
- **The date-rule gain is partly by construction.** Generated near-miss pairs are all exactly 2 years apart (the planner tries 2 years first), so a 1-year rule blocks them by design. Real near-misses one year apart (consecutive summers) would still pass it.
- **Borderline pairs are logged, not acted on.** Unlinked pairs at or above 0.92 that share a person, and the same photo with dates too far apart, go to `duplicate_candidates`. Family decisions on them (same / different / unsure) become labeled data to recalibrate linking on real families. The edge was chosen from candidate counts per family, in [docs/architecture.md](../architecture.md#borderline-pairs-logged-not-acted-on).
- **M4 plan: three bands,** switched on once the review UI exists: auto-link when certain, ask the family in the middle band, keep separate below it. A link never overwrites facts and can be undone.

## Recommendation

The lowest threshold with no false merge and the highest recall is **0.95** (recall 0.56). Current setting: 0.94.

This report does not change `EVENT_MATCH_THRESHOLD`. The processor steps run in mock mode here: extraction is built from the family's notes and the scene line is a stub, so a real-model processor run would give somewhat different chunk text.
