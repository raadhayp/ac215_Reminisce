# Synthetic data

Reminisce has two kinds of synthetic data:

| Set | What | Where | Used for |
|---|---|---|---|
| **Seed** | 3 hand-built families (`fam-marsh`, `fam-okafor`, `fam-russo`): 24 memories, 25 photos, 12 voice notes | git, `data/synthetic/families/` | the default `make run`, test fixtures, CI |
| **Generated** | datasets from `src/synthetic-generator`: `v2` (30 families, M3), `v3` (300 families, text only, M4) | DVC → GCS, `data/synthetic/generated/<dataset>/` | scale, diversity, labeled hard cases, simulation and recall-model training |

The seed set stays small and hand-checked. Generation is how the data grows.

## How a dataset is generated

```bash
make synth CONFIG=configs/synthetic/v2.yaml
```

The generator runs five steps. Each reads files and writes files, so each can run on its own
(`generator plan|write|media|truth|validate`), so each could become a pipeline component
later.

| Step | Reads | Writes | Model calls |
|---|---|---|---|
| 1. `plan` | the YAML config | `specs.json`, `labels.json`; `truth_specs.json` on the ground-truth side | none |
| 2. `write` | specs, labels | `families/<id>/family.json`, `write_log.json` | one call per family to its writer provider (real mode) |
| 3. `media` | `family.json` files | `families/<id>/media/*` | one image per upload, one TTS call per voice note (real mode, `media: generated`); none for `media: placeholder` |
| 4. `truth` | `family.json` files, `truth_specs.json` | `data/ground_truth/generated/<dataset>/<id>.json` | none |
| 5. `validate` | everything above | `report.json`, `report.md`; exit 1 on failure | local embeddings only |

**Code decides the facts and the writer only writes prose.** The planner picks every
structured field:

- who is in the family and when they were born;
- each memory's date, place, theme and life period;
- who uploads it and who is mentioned;
- which uploads get voice notes, and which are hard cases.

The writer (an LLM from one of three providers, or templates in mock mode) returns only a caption, notes, a photo prompt and a voice script per upload, in a narrow schema
(`WrittenFamily`). Code then assembles `family.json`, fills in file paths and gives each
speaker a distinct TTS voice. So a writer can make text worse, but it cannot change who was
there or when, or quietly drop a hard case.

**Same seed, same dataset.** Every random choice comes from a stream seeded by the config's
seed plus a purpose (`family 3`, `write gen-v2-003 m02 upload 0 attempt 1`). In mock mode the
same config gives byte-identical output, photos included (tested). In real mode every LLM
response is cached under `data/cache/generated/generator/`, keyed by sha256 of the spec, the
feedback, the prompt version and the model, so a re-run costs nothing and gives the same text.
Ages and the "recent" life period are computed as of the config's `reference_year`, so a
re-run next year still matches.

**Mock and real mode.** `MOCK_MODELS=true` (the default) uses a template writer that draws
sentences from seeded phrase banks (`phrases.py`), Pillow placeholder photos and a short
silent WAV with its `.script.txt` (which mock transcription replays). It needs no key, so the
grader and CI can run the whole generator. `MOCK_MODELS=false` uses gpt-5-mini with Structured
Outputs, the image model and the TTS model from `.env`.

## v3: three writer providers and a persona engine (Milestone 4)

v3 is ten times v2: **300 families, text only**. Two things are new, both about *how the text
is written*, never about *what happened*.

**Writers from three providers.** `generator/writers/` has one small module per provider, each
using that provider's official SDK and its own structured-output feature, and each returning
the same `WrittenFamily` model:

| Provider | Module | Call | Model (env, checked 2026-12-01) | Price per 1M tokens in / out |
|---|---|---|---|---|
| OpenAI | `openai_writer.py` | `responses.parse(text_format=WrittenFamily)` | `GENERATOR_MODEL_OPENAI=gpt-6-luna` | $0.10 / $0.50 |
| Anthropic | `anthropic_writer.py` | `messages.parse(output_format=WrittenFamily)` | `GENERATOR_MODEL_ANTHROPIC=claude-haiku-5-5` | $0.10 / $0.50 |
| Google | `gemini_writer.py` | `models.generate_content(response_schema=WrittenFamily)` on Vertex AI | `GENERATOR_MODEL_GEMINI=gemini-3.8-flash` | $0.75 / $3.75 |

The planner draws each family's provider from `writer_mix` in the config (seeded, stratified:
100 families each in v3) and records it in `specs.json`. The provider and model that actually
wrote a family go into `family.json` (`"generator": {"writer", "model"}`, which the collector
ignores), `write_log.json` and the report. Gemini runs on Vertex AI with Application Default
Credentials (`GCP_PROJECT`, `GEMINI_LOCATION=global`; the model is not served from us-east1),
so it is billed to the Google Cloud project; `GEMINI_API_KEY` switches to the Gemini API.
Application Default Credentials prefer `GOOGLE_APPLICATION_CREDENTIALS`: if `.env` points it at the
DVC service-account key, which has no Vertex AI role, every Gemini call gets a 403 and falls back
to OpenAI. `make synth` re-reads `.env`, so comment that line out for the run (or call the
generator directly with the variable unset); your `gcloud auth application-default login` is then used. The first real v3 attempt hit exactly this.

**Fallback.** A provider without credentials, or one that fails a family twice (an API error
after the SDK's own retries, or text that fails the checks), hands that family to the OpenAI
writer, and the log says why. One family's failure never stops the run: families are written
in parallel (`GENERATOR_CONCURRENCY`, default 8), and a family that still fails is dropped
and reported. The plan, and so every fact, is the same whichever provider writes.

**Personas.** Each uploader gets a persona of five traits, sampled from the config with its
own seeded stream (`generator/personas.py`):

| Trait | Values (v3 weights) |
|---|---|
| verbosity | terse 10–30 words (2), moderate 30–70 (2), expansive 70–130 (1) |
| warmth | reserved (1), warm (2), effusive (1) |
| detail focus | sensory, people, places, objects (1 each) |
| date style | precise, approximate, relative (1 each); never a different year than planned |
| register | plain (2), formal, colloquial, heritage words (1 each) |

The writer gets each uploader's persona as plain style sentences. **Personas change tone,
never content**: the planner has already fixed every date, place and person, the instructions
say the plan and the sparse rules win, and the checks reject notes that contradict them.
Verbosity is weighted toward short notes because the 50 pilot descriptions are short and
uneven (median about 22 words, length CV 0.64) while v2's single writer produced about 72
words every time (CV 0.08). The template writer (mock mode) follows verbosity only.

**Text only.** `media: placeholder` makes the generator's free placeholders even in real mode:
a caption-coloured photo per upload, and a short silent WAV plus its `.script.txt` per voice
note, which mock transcription replays. v3 can therefore still be ingested by the app with
stub models at no cost. v3's media are placeholders, not photos or speech.

### What v3 changes for the recall model, and what it does not

Be precise about this in the Q&A. The recall model's features come from the plan, not the
prose: date, life period, emotional weight, the number of verified facts (date, place,
people), conflicts, people, voice-note presence and graph connectivity
(`reminisce_common.features.memory_infos_from_family`). The simulator draws outcomes from the
hidden ground truth. So **writer and persona text diversity does not reach the recall model**;
a v3 written by templates and a v3 written by three LLMs give the recall model the same rows.
The model's gains come from **more families, memories and simulated timelines** (333 simulated
people instead of 33), which the free planner and simulator provide.

Text diversity matters where text is read: retrieval, chat and event linking. We measure it
there and against real data:

- `style_diversity` (a new corpus check, below) and the report's style table: note length and
  vocabulary by writer and by persona trait;
- [`examples/synthetic_vs_real.md`](examples/synthetic_vs_real.md): length, facts per item and
  per 100 words, people per item, first-person share and vocabulary for v3 (by writer and
  persona) against the 50 pilot descriptions, aggregates only
  (`python -m generator.compare_real`).

## The config: what controls diversity

Everything about a dataset is in `configs/synthetic/<name>.yaml`. Weights are relative.

| Axis | v2 setting | Notes |
|---|---|---|
| Size | 30 families, 6–10 memories each, voice notes on 35% of uploads | |
| Cultural background | 12 backgrounds, equal weight | names, places and dishes per background in `banks.py` |
| Home | 30% outside the US | Lagos, Naples, Hanoi, Toronto, ... |
| Focal person's birth decade | 1930s to 2000s | the 2000s are young healthy adults, our baseline |
| Family structure | multigenerational, nuclear, small, single uploader, friends only | the last two answer "what if someone has no family?" |
| Life periods | childhood 30%, young adult 30%, midlife 25%, recent 15% | same rule as the processor (`reminisce_common.dates.life_period`) |
| Themes | 12 (holidays, work, migration, school, sport, music, food, loss, wedding, new baby, travel, home) | each memory gets the least-used theme that fits its period |
| Profiles (hidden) | healthy 45%, mild decline 30%, moderate decline 25% | decline only for focal people aged 55+ |
| Forgetting rules (hidden) | exponential 40%, power law 30%, retrograde gradient 30% | retrograde goes to decline profiles |
| Hard cases | see below | each labeled in `labels.json` |

The planner uses **stratified sampling**: instead of drawing 30 families independently (where
a 10% category can easily get zero), it hands out exact counts in proportion to the weights and
shuffles them. The realized mix matches the config up to rounding, and the report shows both.

Two limits are structural. A young focal person has no "midlife" or "recent" memories, and
migration memories only fit families who moved to the US. So the realized life-period mix leans
toward childhood (v2: 0.38 vs 0.30). It is within the tolerance and shown in the report.

## Hard cases

| Case | What it is | What it tests | v2 |
|---|---|---|---|
| Same-event pair | two relatives upload the same memory; half disagree on the year or the place | event linking and conflict flags | 9 |
| Alias | one person mentioned as "Bisi" in one memory and "Bisola" in another, alias declared | entity resolution | 9 |
| Near-miss pair | two **different** memories with the same people and place, 1–2 years apart | the merge threshold must not merge them | 9 |
| Sparse item | notes of a few words, no date, or nobody named | the pipeline copes with thin input | 21 |

The labels live in `labels.json`, never in `family.json`, so the pipeline cannot see them. They
are what `scripts/calibrate_threshold.py` uses to measure the event-match threshold.

## Validation: every check and why it exists

Family-level checks run as soon as a family is written. If one fails, the family is rewritten
with the problems fed back to the writer, up to `max_retries` (2) times, and then dropped. The
report lists every retry and every dropped family with its last problems. Media is only made
for families that passed, so no money is spent on a family that gets dropped.

| Check | Level | Fails when | Why |
|---|---|---|---|
| `schema` | family | `family.json` does not match the `SyntheticFamily` model | the collector would reject it |
| `consistency` | family | the collector's own rules fail: one focal person, plausible ages, nobody in a memory before birth, uploader in the family, files exist | one validator for collected and generated data (`reminisce_common.validation`) |
| `narrative` | family | notes outside the word range, notes that name nobody (unless labeled sparse), a caption that repeats the notes | thin or copied text makes useless memories |
| `life_period` | family | a date is outside the life period the plan asked for, or the notes state a different year | keeps the life-period mix real, and catches an LLM inventing dates |
| `near_duplicates` | family | two memories in a family have cosine ≥ 0.93 (bge-small, the processor's model), unless labeled near-miss | the writer repeating itself inside a family |
| `isolation` | family | a ground-truth field or value (`forgetting_rule`, `power_law`, ...) appears in `family.json` | the system must never see its own answers |
| `content` | family | clinical or diagnostic words (dementia, diagnosis, symptom, ...), or a person's name in a photo prompt | no clinical claims; image models should not be asked for named people |
| `template_collapse` | corpus | the share of distinct 5-word phrases used by two or more families is above the limit | a writer falling back to one template across families |
| `style_diversity` | corpus | note lengths barely vary (length CV below `min_length_cv`), or terse personas write as much as expansive ones | a writer ignoring the personas; v2's one-writer text has CV 0.078, v3's limit is 0.2 |
| `coverage` | corpus | any category's realized share is more than 0.12 away from its target | the diversity the config promised is the diversity delivered |
| `hard_cases` | corpus | a label is not realized in the data, or there are fewer than the config asks for | the hard cases calibration depends on actually exist |
| `isolation_files` | corpus | the ground-truth folder is under a `synthetic/` folder or inside the dataset, or any dataset JSON has a ground-truth field | ground truth stays out of every pipeline container |

With fewer than `min_families_for_rates` (15) families, `coverage` and the hard-case counts
report **SKIPPED (n too small)** instead of pass or fail: shares of 2 families mean nothing.
Labels are still checked against the data at any size.

The template-collapse limit comes from measured runs. The v2 text from the real-model run (gpt-5-mini) scores
0.003: almost no 5-word phrase is shared between families. The template writer scores 0.19 on
the same plan. The v2 limit for LLM text is 0.05, about 15 times the real value and well
below template text, so an LLM writer that falls back to templates fails. The template writer
repeats sentences by design and has its own limit (0.25 in v2, 0.5 in `ci.yaml`), so a no-key
run of either config still passes.

The first real-model run also corrected a check. The content check flagged the word "patient", which
families use as an adjective ("she was always so patient") and nurses use about their work.
That caused 9 of the 12 retries and dropped one family, so the word was removed from the list.
The diagnostic terms stay.

The full report of the v2 real-model run is in [`docs/examples/synthetic_report_v2.md`](examples/synthetic_report_v2.md).

## Ground truth

`truth` writes one file per family to `data/ground_truth/generated/<dataset>/`, in the same
format as the seed families' files. Each memory gets a `baseline_strength` from its emotional
weight (+0.06 per point above 3), its age (older memories are stronger under
`retrograde_gradient`, slightly weaker otherwise), the profile's severity, and seeded noise.
The session simulator reads these files to produce simulated sessions. No ingestion or app
container mounts them: the generator writes them, and only the session simulator reads them,
on the host or when the trainer's `simulate` and `policy` steps call it (the model-training
image, also in the Vertex pipeline's simulate step).

## Cost guard

Before any paid call, the generator prints an estimate. If it is above `max_cost_usd` in the
config, it stops unless you pass `--yes` (`make synth ... YES=1`). Mock mode never pays.

Prices are in the config, checked on 2026-11-11. The v2 real-model run (2026-11-11) was estimated at
$14.79 before writing and $14.43 once the voice scripts existed. It cost about **$14.43**:

| Part | Estimate | Actual |
|---|---|---|
| Writer, gpt-5-mini (40 calls incl. retries) | $0.34 | $0.18 |
| Photos, gpt-image-2 1024² medium (260) | $13.78 | $13.78 |
| Speech, gpt-4o-mini-tts (84 notes, 23,834 characters) | $0.67 | $0.48 |
| **Total** | **$14.79** | **$14.43** |

"Actual" is units used times the config prices, not an invoice; the OpenAI usage page is the
final word. One photo was blocked by OpenAI's output moderation (a memorial scene) and
succeeded on retry; the blocked attempt may also have been billed (about $0.05). Photos are
95% of the cost. `report.md` shows $14.29: it counts only the writer responses the final
dataset uses ($0.14, not the abandoned retries) and the media of the final media run, not two
photos made before that run was restarted with concurrent calls ($0.11).

## Scaling to 300 families (v3)

`configs/synthetic/v3.yaml` is v2 with `families: 300`, the same diversity targets, the
writer mix and personas, and `media: placeholder`. With real photos and speech 300 families
would cost about $150; text only, the estimate is **$2.73 before retries** (OpenAI $0.30,
Anthropic $0.29, Gemini $2.14; `generator estimate` prints it from `specs.json` without any
call). Families are written in parallel.

Scaling surfaced two planner bugs that 30 families never hit, both fixed in `plan.py` and
tested: a decade date ("1940s", read as 1940) could start before the focal person's birth, and
a hard case that shifts a date by a year or two could move it before the birth of someone in
the memory. Each made a family fail the consistency check on every retry (13 of 300 in the
first mock run); with the fixes all 300 pass. v2's plan is unchanged.

```bash
make synth CONFIG=configs/synthetic/v3.yaml                       # mock: free, any machine
generator estimate --config configs/synthetic/v3.yaml --out data/synthetic/generated/v3
MOCK_MODELS=false make synth CONFIG=configs/synthetic/v3.yaml     # real writers (cost guard)
```

The v3 report: [`examples/synthetic_report_v3.md`](examples/synthetic_report_v3.md).

## How Milestone 3 uses it

The recall-model pipeline (`src/ml-workflow`) starts from a generated dataset's `family.json`
files and ground truth: its first step runs the session simulator on them. The generator is
not a pipeline step yet; `make pipeline-local` runs it in mock mode only when the v2 set is not
on disk.

## Q&A notes (two sentences each)

**How does generation scale?**
The dataset is defined by a YAML config, so going from 30 to 300 families (v3) is one number
and a cost limit, and families are written in parallel. Every step reads and writes files and caches model responses, so it runs the same
on a laptop or as a Vertex AI component.

**How do you know the generated data is good?**
Twelve automatic checks run on every dataset: schema, the collector's consistency rules, narrative
quality, life-period coherence, near-duplicates, template collapse, style diversity, diversity coverage, hard
cases, ground-truth isolation (checked per family and for the whole dataset) and clinical
wording. A failing family is rewritten with the
problems fed back, then dropped, and the report records all of it.

**Why three writer providers and personas, if the recall model never sees the text?**
The recall model's features come from the plan, so it gains from more families, not from
prose. The prose is what retrieval, chat and event linking read, and one model with one
voice made every note about 72 words long. Three providers and five persona traits make the
text vary the way real descriptions do, which the synthetic-vs-real table measures.

**How is diversity controlled?**
The config sets targets for background, home country, birth decade, family structure, life
period, theme and profile, and the planner hands out exact counts with stratified sampling.
The validator then compares realized shares to targets and fails the dataset if any is more
than 12 points off.

**Why is the ground truth hidden?**
It holds each simulated person's memory strength and forgetting rule, which is what the recall
model will be scored against. If the pipeline could read it, the model could learn the answers
instead of the forgetting process, so no pipeline or app container mounts it.

**Why is anything still in git?**
The three seed families are small hand-checked test fixtures that CI and graders need without
bucket access. Everything generated or real goes to GCS through DVC, and git keeps only the
`.dvc` pointers.

**How does real collection scale to 10+ people?**
The intake CLI turns a 30-minute session into a few commands, with consent, validation and DVC
publishing built in, and the Ed post and participant guide make recruiting repeatable. In
Milestone 4 participants will upload through the deployed app themselves.

**How is privacy protected during intake?**
Nothing is saved without a typed "yes" per item, and external models are a separate opt-in.
Photos are re-encoded from pixels so EXIF and GPS data are dropped, files get hash names, and
the status report prints counts, not names.

**How do you know re-ingestion is reproducible?**
`make repro-check` ingests the seed set twice from scratch and requires identical chunk text
and embedding cosine ≥ 0.9999, and compares against a committed baseline. It holds because the
chunk template is deterministic, the embedding model is pinned and runs locally, and model
responses are cached by content hash.
