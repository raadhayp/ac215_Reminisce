# synthetic-generator

Generates synthetic family-memory datasets that look like what families upload, checks them,
and labels the hard cases. Output goes to DVC, not git. Full description, every check and
the Q&A notes: [`docs/synthetic_data.md`](../../docs/synthetic_data.md).

```bash
make synth CONFIG=configs/synthetic/ci.yaml     # 2 families, no API key needed
make synth CONFIG=configs/synthetic/v2.yaml     # 30 families
make synth CONFIG=configs/synthetic/v3.yaml     # 300 families, text only, 3 writers + personas
make synth-validate CONFIG=configs/synthetic/v2.yaml
make synth-push                                  # dvc add + dvc push the generated folders
```

Run alone without make (the Makefile first loads `.env.example`, then `.env`, because
`EMBEDDING_MODEL` is required), or in its Docker image (compose profile `generate`):

```bash
set -a; source .env.example; set +a
uv run --project src/synthetic-generator --frozen generator run --config configs/synthetic/ci.yaml \
  --out data/synthetic/generated/ci --truth-out data/ground_truth/generated/ci \
  --cache-dir data/cache/generated/generator
docker compose --profile generate run --rm synthetic-generator run \
  --config /configs/synthetic/ci.yaml --out /data/synthetic/generated/ci \
  --truth-out /data/ground_truth/generated/ci --cache-dir /data/cache/generated/generator
```

Each step can also run on its own. Every step reads from paths and writes to paths:

```bash
generator plan     --config C --out OUT --truth-out TRUTH  # specs.json, labels.json | truth_specs.json
generator write    --config C --out OUT                    # families/<id>/family.json, write_log.json
generator media    --config C --out OUT                    # families/<id>/media/*
generator truth    --config C --out OUT --truth-out TRUTH  # TRUTH/<id>.json
generator validate --config C --out OUT --truth-out TRUTH  # report.json, report.md; exit 1 on fail
generator run      ...                                     # all of the above in order
generator estimate --config C --out OUT                    # real-mode writing cost per provider, no calls
python -m generator.compare_real --real data/raw/real --dataset OUT... --out FILE  # vs pilot, aggregates
```

| Module | Role |
|---|---|
| `config.py` | The YAML config: size, diversity targets, hard-case rates, thresholds, prices |
| `settings.py` | Environment variables (below) and the OpenAI client |
| `specs.py` | Data classes passed between steps: family specs, labels, what a writer returns |
| `banks.py` | Names, places and dishes for each cultural background |
| `phrases.py` | Theme sentence banks (template writer) and venue names (planner) |
| `sampling.py` | Seeded random streams and stratified allocation |
| `plan.py` | Step 1: config + seed → family specs, hard-case labels, hidden truth specs |
| `template_writer.py` / `llm_writer.py` | Step 2 writers: mock (templates), or the LLM prompt and response cache |
| `writers/` | One module per provider (OpenAI, Anthropic, Gemini), each with its SDK's structured output |
| `personas.py` | Five narrator traits per uploader, sent to the writer as style only |
| `compare_real.py` | Synthetic vs pilot descriptions: aggregate text statistics |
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

## Environment variables

| Variable | Use |
|---|---|
| `MOCK_MODELS` | `true` (default): templates and placeholder media, no API calls |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | real mode; a provider without a key hands its families to the fallback |
| `GENERATOR_MODEL_OPENAI` / `_ANTHROPIC` / `_GEMINI` | each provider's writer model (the OpenAI one falls back to `GENERATOR_MODEL`, then `EXTRACTION_MODEL`) |
| `GCP_PROJECT`, `GEMINI_LOCATION` | Gemini on Vertex AI with Application Default Credentials (`global`; default). Unset `GOOGLE_APPLICATION_CREDENTIALS` if it points at the DVC key, which cannot call Vertex AI |
| `GEMINI_API_KEY` | optional: use the Gemini API instead of Vertex AI |
| `GENERATOR_CONCURRENCY` | families written at the same time in real mode (default 8) |
| `IMAGE_GEN_MODEL`, `TTS_MODEL` | photos and voice notes in real mode |
| `EMBEDDING_MODEL` | near-duplicate checks between memories |

Tests: `uv run --frozen pytest` from this folder (no database, no API key), or `make test`.
