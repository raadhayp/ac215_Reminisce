# How we select the recall model

Written and committed before experiments E1–E3 ran. `select()` in
`src/model-training/trainer/experiments.py` implements exactly this text.

## What the model predicts

The probability that the person recalls a memory **unaided** (at hint level 0) if we cue it
now. Label: `y = 1` if a cue that started at hint level 0 ended `unaided`. Cues that started
at a higher hint level carry no unaided label and are not training rows.

## Data and splits

- Training data: simulated sessions from `make simulate` (33 synthetic families: 3 seed, 30
  generated; baseline and random policies; 3 seeds; 30 sessions each). Every W&B run records
  the dataset's version ID.
- Split **by family** (held-out people), never by row: 60 / 20 / 20 train / validation /
  test, stratified by forgetting rule, by sorting families on a hash of their id and cutting
  60/20/20. The same data gives the same split on every run, but adding families moves the
  cut points: from v2 to v2+v3, 8 of the 33 shared families changed split. A fixed hash
  threshold per split (M5) would keep a family's split across data versions.
- All model choices use **validation** only. The test set is scored **once**, for the
  selected model only.

## Candidates

Six families with the same features, split and interface: constant base rate, per-memory
smoothed unaided rate, logistic regression, LightGBM, a small MLP, and half-life regression
(HLR). Tunable families (HLR, logistic, LightGBM, MLP) get a grid sweep of at most 15 runs
each (E3). Constant and per-memory have nothing to tune; their E1 run is their best run.

## The rule

1. For each family, take its **best tuned run**: the lowest validation log-loss in its sweep.
2. **Calibration gate:** drop any candidate whose validation expected calibration error
   (10 equal-width bins) is above **0.05**. The adaptive policy turns p into hint levels with
   fixed thresholds (0.3 / 0.5 / 0.7), so a miscalibrated p gives the wrong level even when
   the ranking is good.
3. **Lowest validation log-loss wins.** Log-loss rewards both ranking and calibration, which
   is what the policy needs.
4. **Tie-break towards simplicity:** if a simpler candidate is within **0.005** log-loss of the
   lowest, pick the simplest one. Order, simplest first: HLR < logistic < MLP < LightGBM.
   A model we can explain in the Q&A and in a family-facing UI is worth a small loss in fit.
5. **Baseline check:** the winner must beat the per-memory rate on validation AUC. If it
   does not, we still report it, and say plainly that it does not.
6. Fit the winner on the training families and score it **once** on the test families:
   AUC, log-loss, Brier, ECE and a reliability curve.

## What we report regardless of the outcome

Every run's numbers go into `docs/examples/experiments.md` (generated from the saved results),
including runs that lose. If HLR does not win, we say so and show what it costs in log-loss;
if no model beats the per-memory baseline, we say so.

## Why not just pick the best AUC

AUC ignores calibration, and the policy uses the probability itself, not only the ranking.
Picking the best of many runs on one number also overfits the validation set; the
simplicity tie-break and the single test evaluation limit that.
