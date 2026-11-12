# Experiments

`results/*.json` are written by `make experiments` (code: `trainer/experiments.py`) and turned
into `docs/examples/experiments.md` by `make experiments-report`. Each experiment is a W&B
group in project `reminisce-recall`.

| ID | Question | Runs |
|---|---|---|
| E1 | Which model family? | constant, per-memory rate, logistic, LightGBM, MLP, HLR; full features, default settings |
| E2 | Which features matter? | HLR (and logistic) on counts -> + memory -> + graph (connectivity) -> + hint history |
| E3 | Tuning | Grid sweeps (W&B sweeps when online): HLR 12, logistic 5, LightGBM 12, MLP 12 runs |
| E4 | Robustness to wrong assumptions | Train on exponential-forgetting families, test on power-law and retrograde-gradient |
| E5 | Does more data help? | 25 / 50 / 100% of training families |

`selection.json` applies `docs/model_selection.md` to E1 and E3. `final.json` is the selected
model scored once on the test families. `policy.json` compares the adaptive policy with the
fixed-hint baseline and a random policy on held-out families.
