# Data versioning

Git is not our data store. Real and generated data sit side by side in our GCS bucket, tracked
by DVC; git holds only their `.dvc` pointers. The one exception is a small hand-built seed set,
kept in git on purpose (see below).

## Layout

```
data/synthetic/families/        3 hand-built seed families: the in-git sample and test fixtures   git
data/synthetic/generated/       generated datasets, one folder per dataset (v2, ...)              DVC → GCS
data/ground_truth/              ground truth for the 3 seed families (small JSON)                 git
data/ground_truth/generated/    ground truth for generated datasets                               DVC → GCS
data/cache/synthetic/           recorded model responses for the seed families (~300 KB)          git
data/cache/generated/           recorded model responses for generated data, and the generator's
                                own LLM writer cache                                              DVC → GCS
data/cache/real/                recorded model responses for real data                            DVC → GCS
data/raw/real/                  real photos, voice notes and manifests                            DVC → GCS
data/uploads/                   files uploaded through the app (runtime data, local or GCS)       neither
```

The DVC pointers are `data/synthetic/generated.dvc`, `data/ground_truth/generated.dvc`,
`data/cache/generated.dvc`, `data/raw/real.dvc` and `data/cache/real.dvc`. The generated ones
are created by the first `make synth-push`. Each pointed-to folder is gitignored. The DVC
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
mode replays real whisper-1 and gpt-5-mini output for them without an API key.

## The data version ID

The data-collector computes one ID per run and writes it to `pipeline_runs.data_version`:

```
syn-<hash of data/synthetic/families>+gen-<hash of GENERATED_DIR | none>+real-<real.dvc md5 | none>
```

Example: `syn-10d00691+gen-e3ecede4+real-4a1d0b46` (seed, the `ci` generated dataset, the pilot).

- **syn** is the first 8 hex of sha256 over sorted `path:sha256` lines of every seed file. It
  changes whenever a seed file changes.
- **gen** is the same hash over the generated folder the collector loaded. We hash the files,
  not the `.dvc` pointer, because right after `make synth` the pointer is missing or stale
  until someone runs `make synth-push`. The files are what the containers actually read.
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

## Reproducing a version

```bash
git checkout data-v2                     # code, seed set and every .dvc pointer for that version
make data-pull                           # fetch generated + real data from GCS (needs credentials)
SYNTHETIC_SETS=seed,generated make clean run
```

The footer shows the same data version as the original run. Generated data can also be rebuilt
without the bucket: `make synth CONFIG=configs/synthetic/v2.yaml` reproduces a mock-mode dataset
byte for byte, and the text of a real-mode one from its cached LLM responses (in `data/cache/generated/`); real photos and voices come from the bucket.

Tag convention: `data-v1`, `data-v2`, ... on the commit where the data changed. A tag marks a
dataset, not a code release.

## Adding data

```bash
# generated
make synth CONFIG=configs/synthetic/v2.yaml   # writes data/synthetic/generated/v2 + its truth
make synth-push                               # dvc add the 3 generated folders, dvc push, print git commands

# real (see docs/real_data_protocol.md)
make intake ARGS="add-item ..."               # consent, metadata stripping, validation
make intake ARGS="publish"                    # dvc add data/raw/real, dvc push, print git commands
```

Then commit the updated `.dvc` files and tag `data-vN`.

Credentials: `GOOGLE_APPLICATION_CREDENTIALS` in `.env` points to a service-account key
stored **outside the repo** (e.g. `~/.config/reminisce/gcp-key.json`). The service account
needs object read/write on the bucket **and** `storage.buckets.get` (DVC checks the bucket
before transferring); `roles/storage.objectAdmin` plus `roles/storage.legacyBucketReader`
on the bucket covers both.
