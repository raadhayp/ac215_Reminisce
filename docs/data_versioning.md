# Data versioning

Git is not our data store. Real and generated data sit side by side in our GCS bucket, tracked
by DVC; git holds only their `.dvc` pointers. The one exception is a small hand-built seed set,
kept in git on purpose (see below).

## Layout

```
data/synthetic/families/        3 hand-built seed families: the in-git sample and test fixtures   git
data/synthetic/generated/       generated datasets, one folder per dataset (v2, v3)               DVC → GCS
data/ground_truth/              ground truth for the 3 seed families (small JSON)                 git
data/ground_truth/generated/    ground truth for generated datasets                               DVC → GCS
data/cache/synthetic/           recorded model responses for the seed families (~300 KB)          git
data/cache/generated/           recorded model responses for generated data, and the generator's
                                own LLM writer cache                                              DVC → GCS
data/cache/real/                recorded model responses for real data                            DVC → GCS
data/raw/real/                  real photos, voice notes and manifests                            DVC → GCS
data/raw/real/followup/         confirmed follow-up rows (attempts.parquet, manifest.json)       DVC → GCS
data/uploads/                   files uploaded through the app (runtime data, local or GCS)       neither
```

The DVC pointers are `data/synthetic/generated.dvc`, `data/ground_truth/generated.dvc`,
`data/cache/generated.dvc`, `data/raw/real.dvc` and `data/cache/real.dvc`. The generated ones
were created by `make synth-push`, which also updates them. Each pointed-to folder is gitignored. The DVC
remote is `gs://$GCS_BUCKET/dvc`; `make setup` writes it into `.dvc/config.local`, which git
ignores, so the bucket name is never committed.

## Why the seed set is still in git

The three seed families are about 6 MB: 25 photos, 12 voice notes and three `family.json`
files, written and checked by hand. They stay in git because:

- **CI and graders have no bucket access.** The integration tests rely on hard cases in them
  (the conflicting citizenship year in `fam-okafor`, the "Grandpa Joe" / Joseph Russo alias in
  `fam-russo`). Without them in git, `make run` and `make test` would need GCP credentials.
- **They are small and do not grow.** All growth happens in generated and real data, which
  go to DVC.
- Our TF said a very small amount of synthetic data in git is fine.

Their recorded model responses (`data/cache/synthetic/`) stay in git for the same reason: mock
mode replays real whisper-1 and gpt-6.1-terra output for them without an API key.

## The data version ID

The data-collector computes one ID per run and writes it to `pipeline_runs.data_version`:

```
syn-<seed families hash>+gen-<generated families hash | none>+real-<real.dvc md5 | none>
```

Example at tag `data-v2.1`: `syn-00d53aea+gen-da0b3dfd+real-4a1d0b46` (the seed set, generated
dataset v2, the team pilot). From `data-v3` on, the real part is `real-da94557b`. "syn" is the seed set: `SYNTHETIC_SETS=seed`, families `fam-*`.

- **syn** is the first 8 hex of sha256 over sorted `path:sha256` lines for exactly what the
  collector loads: every seed `family.json` and the photos and voice notes it references.
  Reports, logs, labels and voice-note scripts (written from `family.json`) are left out.
- **gen** is the same hash over the generated families the collector loaded. We hash the
  files, not the `.dvc` pointer, because right after `make synth` the pointer is missing or
  stale until someone runs `make synth-push`. The files are what the containers actually read.
- **real** is the directory md5 DVC writes into `data/raw/real.dvc`. Real data only enters the
  repo through `dvc add`, so the pointer always matches.
- A part is **none** when that data was not loaded in the run: generated data not requested in
  `SYNTHETIC_SETS`, or no real manifests (a grader without bucket access), even if git has a
  pointer for it. The ID describes the data the containers consumed.

Every memory event, fact and chunk stores its `pipeline_run_id`, so any memory traces back to a
data version, a git commit (`GIT_COMMIT`, set by `make run`) and the model IDs
(`pipeline_runs.models`). The UI footer shows the latest run.

## Which data each container loads

`SYNTHETIC_SETS` picks the synthetic data: `seed` (the default, same as Milestone 2) or
`seed,generated` (also every dataset under `GENERATED_DIR`).

```bash
make run                                 # seed only: syn-...+gen-none+real-...
SYNTHETIC_SETS=seed,generated make run   # seed + every generated dataset you have pulled
```

| Container | Reads | Mount |
|---|---|---|
| data-collector | `data/synthetic` (seed + generated), `data/raw/real` (+ `real.dvc` for the hash) | read-only |
| data-processor | the same media + `data/cache` (reads in mock mode, writes in real mode) and `data/uploads` | media read-only, cache read-write |
| api-service | `data/synthetic`, `data/raw/real`, `data/uploads` (to serve files) | uploads read-write |
| synthetic-generator (profile `generate`, not in `make run`) | `configs/`; writes `data/{synthetic,ground_truth,cache}/generated` | read-write |
| postgres | nothing from `data/` | — |

The processor keeps recorded model responses apart by source: seed data in
`data/cache/synthetic/` (git), generated data in `data/cache/generated/` (DVC), real data and
app uploads in `data/cache/real/` (DVC). So nothing generated or real can end up in the git
cache. `data/ground_truth` is mounted only into the generator, and only its `generated/` part.
The session simulator reads it outside compose: on the host (`make simulate`) or in the
model-training image when the trainer's `simulate` and `policy` steps call it.

## Reproducing a version

```bash
git checkout data-v2.1                   # code, seed set and every .dvc pointer for that version
make data-pull                           # fetch generated + real data from GCS (needs credentials)
SYNTHETIC_SETS=seed,generated make clean run
```

The footer shows the same data version as the original run. Generated data can also be rebuilt
without the bucket: `make synth CONFIG=configs/synthetic/v2.yaml` reproduces a mock-mode dataset
byte for byte. For a real-model dataset it rebuilds the text from the cached LLM responses
(in `data/cache/generated/`); its photos and voices come from the bucket.

Tags: `data-vN` on the commit where the data changed, and `data-vN.M` when only a dataset's
reports or logs changed. A tag marks a dataset, not a code release. Four tags exist.
`data-v2` and `data-v2.1` hold the same 30 generated families and the team pilot; v2.1 only corrects the model names in
v2's report (`report.md`, `report.json`, `media_log.json`). Since the ID hashes only what the
collector loads, both give `gen-da0b3dfd`; use `data-v2.1` for the correct report. (Before
this rule the ID hashed every file in the folder, so the two tags gave `gen-0a587e69` and
`gen-ee8517dc`, and the seed set was `syn-10d00691`.) `data-v3` adds the 10-person pilot batch
to `data/raw/real` (`real.dvc`: 133 files, `real-da94557b`); the batch's recorded model responses
were added to `data/cache/real` in a later commit (`ba16bb6`).

### Milestone 4: `data-v4` and `data-v5`

| Tag | Adds | Where | Status |
|---|---|---|---|
| `data-v4` | the pilot's follow-up (wave 2) rows: one `recall_attempts` row per memory shown, scored by two models with rubric adjudication and not reviewed by a person (`scored_by: llm-crosschecked`, loaded with `--allow-unconfirmed`), with outcome, hint level, latency, `saw_notes` and the per-memory detail counts | `data/raw/real/followup/attempts.parquet` + `manifest.json`, inside `data/raw/real.dvc` (so the `real-…` part of the ID changes) | set after `followup.py load --allow-unconfirmed` + `make intake ARGS="publish"`: `real-20294761` (136 files; the 3 new ones are `followup/attempts.parquet`, `manifest.json` and `new_details.json`), tag `data-v4` |
| `data-v5` | generated dataset `v3`: 299 families (300 planned), text only, written by three providers | `data/{synthetic,ground_truth,cache}/generated/v3/` (the `generated.dvc` folders) | done: tag `data-v5` on commit `e5abfaf`; 4,089 files pushed to the DVC remote |

Recordings, transcripts and draft scores of the follow-up calls are never versioned: they stay
on the team laptop, outside the repository. Only the scored rows go to DVC. No person reviewed them: they were scored by an OpenAI model, scored again blind by a Claude
model, and the disagreements were adjudicated against the rubric
([`collection/followup_results.md`](collection/followup_results.md#scoring-and-cross-check)).
The `data-v4` ID and commit: `real-20294761` (136 files; the 3 new ones are `followup/attempts.parquet`, `manifest.json` and `new_details.json`), tag `data-v4`

`data-v5` (Milestone 4; `data-v4` holds the follow-up session rows) adds generated dataset
`v3`: 299 families written by three LLM providers with personas, text only (placeholder
photos and silent voice notes with scripts), its ground truth and the recorded writer
responses, all in the same `generated.dvc` folders as v2. The simulator and recall model read
v3's `family.json` files and ground truth; the app can ingest them with stub models.

## Adding data

```bash
# generated
make synth CONFIG=configs/synthetic/v2.yaml   # writes data/synthetic/generated/v2 + its truth
make synth-push                               # dvc add the 3 generated folders, dvc push, record the
                                              # simulator inputs, print git commands

# real (see docs/real_data_protocol.md)
make intake ARGS="add-item ..."               # consent, metadata stripping, validation
make intake ARGS="publish"                    # dvc add data/raw/real, dvc push, print git commands
```

Then commit the updated `.dvc` files and tag `data-vN` (or `data-vN.M`, see above).
`make data-push` pushes every DVC-tracked folder again and records the simulator inputs the
same way.

### New data retrains the model (Milestone 5)

Adding data also records the recall model's training inputs. After `dvc push`,
`make synth-push` and `make data-push` run `UPLOAD_ONLY=1 bash src/ml-workflow/run_vertex.sh`,
which:

1. uploads the simulator inputs (every `family.json` and the hidden ground truth, no media) to
   `gs://$GCS_BUCKET/datasets/sim-inputs/<inputs hash>/`, unless that folder already exists;
2. writes `gs://$GCS_BUCKET/datasets/sim-inputs/latest.json` with `inputs_uri`,
   `data_version` and `generated` (the generated datasets used, default `v2,v3`).

The data version of a training run is `commit-<short sha>+inputs-<hash>`: the commit, not the
`data-v*` tag, because the tag is created after this upload. Only `UPLOAD_ONLY=1` writes
`latest.json`, so a training run from a laptop on another branch never changes what `main`
retrains on.

Pushing the new `.dvc` pointers to `main` then starts
[`.github/workflows/retrain.yml`](../.github/workflows/retrain.yml) (it runs on any change to
`data/**/*.dvc`, as well as on model code changes). It trains on the inputs `latest.json`
names (`INPUTS=latest`) and redeploys only if the gate promoted the new model
([`src/ml-workflow/README.md`](../src/ml-workflow/README.md#automated-retraining)). It first
ran on GitHub on December 15, 2026 ([run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/49636806414)).

**CI never reads DVC data.** The DVC remote also holds the real pilot data, so no workflow pulls
it: CI tests use the seed set in git and data generated at run time, and the retrain workflow
reads only the recorded simulator inputs: its service account, `reminisce-deploy`, cannot read
the files in the DVC remote (`gs://$GCS_BUCKET/dvc`) and may read only `datasets/sim-inputs/` of the
training data.

Credentials: `GOOGLE_APPLICATION_CREDENTIALS` in `.env` points to a service-account key
stored **outside the repo** (e.g. `~/.config/reminisce/gcp-key.json`). The service account
needs object read/write on the bucket **and** `storage.buckets.get` (DVC checks the bucket
before transferring); `roles/storage.objectAdmin` plus `roles/storage.legacyBucketReader`
on the bucket covers both.
