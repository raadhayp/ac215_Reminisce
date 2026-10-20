# Data versioning

Reminisce uses two tools for data, split by one rule: **anything personal goes to DVC and
Google Cloud Storage, never to git.**

## What each tool tracks

| Data | Where | Tracked by | Why |
|---|---|---|---|
| `data/synthetic/` — 3 families, 25 photos, 12 voice notes, `family.json` | git | git | Fake and small (≈6 MB). Graders need it to run the system with no cloud access. |
| `data/ground_truth/` — hidden evaluation truth | git | git | Small JSON; versioned with the code that will evaluate against it (M3). Never mounted into containers. |
| `data/cache/synthetic/` — recorded real model responses for the synthetic data | git | git | Lets mock mode replay real whisper / gpt-5-mini outputs without an API key. ≈300 KB. |
| `data/raw/real/` — team and friends' real photos, voice notes, manifests | GCS | DVC (`data/raw/real.dvc`) | Real personal media must stay private. Git only stores a pointer (an md5 hash). |
| `data/cache/real/` — recorded model responses for real data (only families that consented to external models) | GCS | DVC (`data/cache/real.dvc`) | Model outputs about real people are as private as the media. |
| `data/uploads/` — files uploaded through the app | local disk or GCS (`STORAGE_BACKEND`) | neither | Runtime data; lives with the database, not with the code. |

DVC remote: `gs://$GCS_BUCKET/dvc`. The bucket name is not committed. `make setup` reads
`GCS_BUCKET` and `GCP_PROJECT` from `.env` and writes the remote into `.dvc/config.local`,
which git ignores.

## The data version ID

The data-collector computes one ID per run and writes it to `pipeline_runs.data_version`:

```
syn-<first 8 hex of sha256 over sorted "path:sha256" lines of every synthetic file>
  +real-<first 8 hex of the directory md5 in data/raw/real.dvc>
```

Example: `syn-5b30005f+real-none`.

- The synthetic part changes whenever any committed synthetic file changes.
- The real part is the hash DVC records when someone runs `dvc add data/raw/real`.
- It is `real-none` when no real data was loaded in that run, even if git contains a `.dvc`
  file (for example a grader without bucket access). The ID describes the data the
  containers actually consumed.

Every memory event, fact and chunk stores the `pipeline_run_id`, so any memory traces back
to a data version, a git commit (`GIT_COMMIT`, set by `make run`) and the model IDs
(`pipeline_runs.models`). The UI footer shows the latest run.

## Which data version each container uses

| Container | Reads | Mount |
|---|---|---|
| data-collector | `data/synthetic`, `data/raw/real` (+ `real.dvc` for the hash) | read-only |
| data-processor | the same media + `data/cache` (reads in mock mode, writes in real mode) and `data/uploads` | media read-only, cache read-write |
| api-service | `data/synthetic`, `data/raw/real`, `data/uploads` (to serve files) | uploads read-write |
| postgres | nothing from `data/` | — |

All containers in one `make run` see the same checkout, so they use the same data version:
the one in that run's `pipeline_runs` row. `data/ground_truth` is not mounted anywhere.

## Reproducing a data version

```bash
git checkout data-v1          # code + synthetic data + .dvc pointers for that version
make data-pull                # fetch the matching real data from GCS (needs credentials)
make clean && make run        # rebuild the graph; the footer shows the same data version
```

Tag convention: `data-v1`, `data-v2`, … on the commit where the data changed. A tag marks a
dataset, not a code release.

## Adding real data (team only)

```bash
cp data/real_template/manifest.example.yaml data/raw/real/<family_id>/manifest.yaml
# put photos/voice notes in data/raw/real/<family_id>/media/, edit the manifest, set consent: true
uvx --from 'dvc[gs]==3.67.1' dvc add data/raw/real
git add data/raw/real.dvc && git commit -m "Add real data batch"
make data-push
git tag data-v2
```

Credentials: `GOOGLE_APPLICATION_CREDENTIALS` in `.env` points to a service-account key
stored **outside the repo** (e.g. `~/.config/reminisce/gcp-key.json`). The service account
needs object read/write on the bucket **and** `storage.buckets.get` (DVC checks the bucket
before transferring); `roles/storage.objectAdmin` plus `roles/storage.legacyBucketReader`
on the bucket covers both.
