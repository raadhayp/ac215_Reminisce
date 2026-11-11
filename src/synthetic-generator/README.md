# synthetic-generator

Generates synthetic family-memory datasets that look like what families upload, checks them,
and labels the hard cases. Output goes to DVC, not git. Full description, every check and
the Q&A notes: [`docs/synthetic_data.md`](../../docs/synthetic_data.md).

```bash
make synth CONFIG=configs/synthetic/ci.yaml     # 2 families, no API key needed
make synth CONFIG=configs/synthetic/v2.yaml     # 30 families
make synth-validate CONFIG=configs/synthetic/v2.yaml
make synth-push                                  # dvc add + dvc push the generated folders
```

Each step can also run on its own. Every step reads from paths and writes to paths:

```bash
generator plan     --config C --out OUT --truth-out TRUTH  # specs.json, labels.json | truth_specs.json
generator write    --config C --out OUT                    # families/<id>/family.json, write_log.json
generator media    --config C --out OUT                    # families/<id>/media/*
generator truth    --config C --out OUT --truth-out TRUTH  # TRUTH/<id>.json
generator validate --config C --out OUT --truth-out TRUTH  # report.json, report.md; exit 1 on fail
generator run      ...                                     # all of the above in order
```

| Module | Role |
|---|---|
| `config.py` | The YAML config: size, diversity targets, hard-case rates, thresholds, prices |
| `banks.py` | Names, places and dishes for each cultural background |
| `phrases.py` | Theme sentence banks (template writer) and venue names (planner) |
| `sampling.py` | Seeded random streams and stratified allocation |
| `plan.py` | Step 1: config + seed → family specs, hard-case labels, hidden truth specs |
| `template_writer.py` / `llm_writer.py` | Step 2 writers: mock (templates) or gpt-5-mini (Structured Outputs) |
| `write.py` | Step 2: assemble `family.json`, run the family checks, retry or drop |
| `checks.py` | Every quality check |
| `media.py` | Step 3: photos and voice notes (real or placeholder), with the cost guard |
| `truth.py` | Step 4: ground truth |
| `validate.py` | Step 5: corpus checks and the report |
| `cost.py` | Cost estimates and the guard |

`MOCK_MODELS=true` (the default) makes no API calls: the template writer and placeholder
media give a byte-identical dataset for the same config. With `MOCK_MODELS=false`, the
generator prints a cost estimate first and stops if it is above `max_cost_usd` unless
`--yes` is passed.

Tests: `uv run pytest` (no database, no API key).
