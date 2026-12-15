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
  threshold per split would keep a family's split across data versions; it was planned for
  M5 and is still future work.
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

## The deploy gate

Selection picks a model family once; after that, every retraining run (the Vertex AI
pipeline, `src/ml-workflow/`) decides on its own whether the new model may replace the one in
production. The register step (`register` in `src/model-training/trainer/pipeline_steps.py`)
promotes a model to `production` only if all three hold:

1. it beats the per-memory rate on validation AUC (rule 5 above);
2. its validation ECE is at most 0.05 (rule 2 above);
3. its validation log-loss is lower than the current production model's, with production
   re-scored on the same validation rows (`evaluate --models-root`, `production_val` in the
   report), so the comparison is like for like. With no production model yet, there is
   nothing to beat.

Otherwise the model is registered as `candidate`, with the reasons. Only a promotion moves
`production.json`, the pointer recall-service loads.

From Milestone 5 this runs without a person in the loop: `.github/workflows/retrain.yml` starts
the pipeline when the trainer, the simulator, the shared feature or scoring code, the pipeline
or a dataset's DVC pointer changes on `main`. It trains on the simulator inputs recorded in
`gs://<bucket>/datasets/sim-inputs/latest.json`, never on the DVC remote, which also holds the
real pilot data. If, and only if, the gate promoted the new model, it starts `cd.yml` to
redeploy. Its first run on GitHub ([run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/49636806414),
December 15, 2026) trained on the same data and code as production and reproduced its
validation metrics exactly (AUC 0.664, log-loss 0.6330, ECE 0.011). The gate needs a strictly
lower log-loss, so the new model was registered as `candidate` (`recall-mlp:v40`) and production
stayed `recall-mlp:v39`.

