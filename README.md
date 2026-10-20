# Reminisce

**A memory companion for brain health.** Families upload photos and voice notes about shared
memories; Reminisce turns them into a **family-verified memory graph** of who, where, when and
what happened, keeping what relatives said strictly apart from what models guess. Later
milestones add an adaptive recall session driven by a learned forgetting model. Everyone sits
somewhere on the cognitive spectrum: healthy people are the baseline and our first real data,
and early cognitive decline (one of us has a family living with young-onset Alzheimer's) is
the motivation. Reminisce is not a medical device and makes no diagnosis.

Harvard AC215 (Productionizing AI) · Milestone 2 · LLM track (RAG pipeline) ·
Raadhay Patel & Zani Xu

---

## Quick start (no API key needed)

```bash
make setup     # creates .env from .env.example (mock mode), checks docker/uv/git
make run       # builds and starts everything; first build takes a few minutes
open http://localhost:3000
```

`make run` ingests 3 synthetic families (24 memories, 25 photos, 12 voice notes), builds the
graph, then serves the app. Mock mode replays **real** recorded model outputs from
`data/cache/synthetic/`, so you see actual whisper and gpt-5-mini results without a key.

| Command | What it does |
|---|---|
| `make test` | pytest for every Python service (models mocked, Postgres via Docker) |
| `make lint` | ruff (Python) + ESLint (frontend) |
| `make demo` | one retrieval per family → `docs/examples/retrieval_example.json` |
| `make export-sample` | one processed photo + voice note → `docs/examples/sample_ingestion/` |
| `make logs` / `make down` / `make clean` | follow logs / stop / stop and delete the database |
| `make lock` | re-resolve every `uv.lock` after editing a `pyproject.toml` |
| `make help` | list every target |

### With a real OpenAI key

```bash
# in .env: MOCK_MODELS=false and OPENAI_API_KEY=sk-...
make clean && make run          # every model call is real, and recorded to data/cache/
make warm-cache                 # or: re-ingest with real models once, then go back to mock mode
make synthetic-media            # (re)generate synthetic photos + voices (skips existing files)
```

---

## Architecture

```mermaid
flowchart LR
    subgraph data["Data (versioned)"]
        SYN["data/synthetic<br/>git"]
        REAL["data/raw/real<br/>DVC → GCS"]
        CACHE["data/cache<br/>recorded model outputs"]
    end
    subgraph pipeline["Ingestion pipeline"]
        COL["data-collector<br/>one-shot job<br/><i>validate · consent · register</i><br/>owner: Raadhay"]
        PROC["data-processor :8100<br/>owner: Raadhay"]
    end
    subgraph models["Models (behind models.py)"]
        W["OpenAI whisper-1<br/>transcript + word timestamps"]
        V["OpenAI gpt-5-mini-2025-08-07<br/>scene description (vision)"]
        X["OpenAI gpt-5-mini-2025-08-07<br/>event extraction"]
        E["BAAI/bge-small-en-v1.5<br/>fastembed, local, 384-d"]
    end
    PG[("PostgreSQL 17 + pgvector 0.8.7<br/>memory graph + embeddings<br/>owner: shared")]
    API["api-service :8000<br/>FastAPI · retrieval · uploads<br/>owner: Zani"]
    FE["frontend :3000<br/>React + nginx (/api proxy)<br/>owner: Zani"]

    SYN --> COL
    REAL --> COL
    COL -->|pending media_items + pipeline_runs| PG
    PG --> PROC
    PROC --> W & V & X & E
    CACHE <-->|mock replay / record| PROC
    PROC -->|events · facts · people · chunks| PG
    FE -->|/api| API
    API -->|family-scoped SQL + vector search| PG
    API -->|query embedding| E
    API -->|POST /process/id| PROC
```

Owners are the proposed split (**team to confirm**): **Raadhay** — data (synthetic + real),
memory-graph schema, data-processor. **Zani** — api-service, retrieval, frontend, CI.
**Shared** — Docker, DVC, GCP.

Full walkthrough of one upload, and pre- vs post-processing: [`docs/architecture.md`](docs/architecture.md).

### Services

| Service | Port | Type | Responsibility |
|---|---|---|---|
| `postgres` | 5433 (127.0.0.1 only) | infra | PostgreSQL 17 + pgvector; schema from `db/init.sql` |
| `data-collector` | — | one-shot job | load + validate synthetic/real data, enforce consent, register `pending` media, record data version |
| `data-processor` | 8100 (127.0.0.1 only) | service | batch on startup; then `POST /process/{id}` for new uploads |
| `api-service` | 8000 | service | REST API for the app; OpenAPI docs at http://localhost:8000/docs |
| `frontend` | 3000 | service | React app served by nginx; `/api/*` proxied to api-service |

Startup order is enforced by compose health checks: postgres healthy → collector exits 0 →
processor healthy (only after its batch) → api healthy → frontend.

### Repository layout

```
db/init.sql                  schema (the memory graph)
src/common/                  shared package: config, db, logging, embeddings, schemas, storage
src/data-collector/          one-shot ingestion job
src/data-processor/          models.py + steps/{transcribe,describe,extract,resolve,link,chunk}.py
src/api-service/             FastAPI app
src/frontend/                React + Vite + nginx
src/{model-training,model-deploy,ml-workflow,deployment}/   placeholders for M3–M5
data/synthetic/  data/ground_truth/  data/cache/synthetic/  data/real_template/
scripts/                     media generator, retrieval demo, sample export
docs/                        architecture, data versioning, evaluation plan, walkthrough, evidence
```

---

## Models

All model IDs come from environment variables and are recorded on every pipeline run
(`pipeline_runs.models`, shown in the app footer).

| Step | Model (pinned) | Settings | Why |
|---|---|---|---|
| Transcription | OpenAI `whisper-1` | `verbose_json`, word + segment timestamps, filler-word prompt | Returns word-level timestamps (`verbose_json`), which we need for pauses and speech rate; the prompt keeps "um/uh" |
| Photo description | OpenAI `gpt-5-mini-2025-08-07` | minimal reasoning, `detail="high"`, Structured Outputs | Cheap vision model; strict schema allows **scene fields only** |
| Event extraction | OpenAI `gpt-5-mini-2025-08-07` | low reasoning, Structured Outputs | Reliable JSON with a claimed source per field |
| Embeddings | `BAAI/bge-small-en-v1.5` via fastembed | 384-d, cosine, local ONNX | Strong small English retrieval model; runs on CPU with no torch, no network, no cost |
| Synthetic photos | OpenAI `gpt-image-1` | 1024², medium quality, fixed prompts | Generated once, committed |
| Synthetic voices | OpenAI `gpt-4o-mini-tts-2025-12-15` | 9 distinct voices, scripts with fillers and pauses | Generated once, committed |

---

## Data

| | Families | Memories | Uploads | Photos | Voice notes |
|---|---|---|---|---|---|
| Synthetic (now, in git) | 3 | 24 | 25 | 25 | 12 |
| Real (team pilot, DVC) | 2 | 11 | 11 | 11 | 0 |

Each synthetic family has a focal person (healthy baseline, mild decline, moderate decline)
and 3–4 relatives. The real pilot follows `docs/real_data_protocol.md`: each of us told the
stories behind our own photos and the other uploaded them as the "family member" (both consented;
photos converted to JPEG with all metadata stripped). Required edge cases are built in: **conflicting details** (two relatives
upload the citizenship ceremony as 1992 and 1993) and **name variants** ("Grandpa Joe" →
Joseph Russo, "Ben" → Benjamin Marsh), plus unknown people who get flagged for confirmation.

- **Synthetic data, hidden ground truth and the synthetic model cache** live in git.
- **Real media and its model cache** are tracked by **DVC** with a GCS remote, never in git.
- **Data version ID**: `syn-<hash>+real-<dvc md5|none>`, stored in `pipeline_runs` and shown
  in the footer. Details: [`docs/data_versioning.md`](docs/data_versioning.md).
- **Hidden ground truth** (`data/ground_truth/`): each focal person's simulated memory
  strength and forgetting rule for Milestone 3 evaluation. It is never mounted into a
  container and no service reads it, so the system cannot learn its own simulator's
  assumptions. Two families deliberately forget by rules the recall model does not assume.
- Real-data collection protocol (consent required): [`docs/real_data_protocol.md`](docs/real_data_protocol.md).

---

## Schema overview

`db/init.sql` — plain relational tables form the graph; every table with family data has
`family_id` and an index on it.

- **Graph:** `families` (`allow_external_models`), `people` (aliases, `needs_confirmation`),
  `memory_events`, `event_people`, `event_media`, `media_items` (`family_notes` stored verbatim).
- **Life period** of an event, from the focal person's age at the time: under 18 childhood,
  under 35 young adult, otherwise midlife, except that midlife events from the last 10 years
  are "recent". Age is checked first, so a young focal person's memories are never all "recent".
- **Provenance:** `facts(field, value, source, verified, conflict_group)` — only
  `family_upload` facts may be verified (a CHECK constraint enforces it).
- **Model outputs:** `transcripts` (raw whisper JSON + voice features), `scene_descriptions`.
- **Retrieval:** `memory_chunks(event_id, embedding vector(384))` with an HNSW cosine index.
- **Sessions (M3 training data):** `sessions`, `recall_attempts(hint_level, outcome, resonance)`.
- **Lineage:** `pipeline_runs(data_version, git_commit, models, counts)`.

---

## Design decisions

| Decision | Why |
|---|---|
| **pgvector instead of ChromaDB** (the course template uses ChromaDB) | One stateful service instead of two: half the setup, backups and Kubernetes StatefulSets. Cloud SQL supports pgvector, so the same schema runs managed in M3/M5. Facts and embeddings live together, so one `family_id` filter isolates every query, vector search included. |
| **Postgres tables as the graph** | People ↔ events ↔ media ↔ facts are simple joins; no graph database to learn or operate. |
| **One memory event = one chunk** | A memory is the natural unit someone asks about. Token-window chunks would split a memory and blend neighbours. Chunks use a fixed template and are rebuilt when an event changes. |
| **Verified facts only from families** | Model outputs are stored as unverified and never overwrite family facts. Code, not the LLM, decides provenance: a value is verified only if the family's own words support it. Conflicts are flagged, never resolved. |
| **Scene-only vision output** | The schema has no field for names, relationships or dates, and the prompt forbids them. A model must never decide who is in a family photo. |
| **Word timestamps for voice** | Pauses, hesitations and speech rate carry signal text does not (TF feedback). Computed from whisper word timings; descriptive only. |
| **Mock mode** | `MOCK_MODELS=true` replays recorded real outputs, else deterministic stubs. Graders without a key see the full system; tests never call an API. |
| **nginx `/api` proxy** | The browser only talks to its own origin; no backend host is baked into JavaScript, and the same build works locally, on Cloud Run and on Kubernetes. |
| **Env-var configuration** | No hosts, ports, buckets or model names in code, so the same images run anywhere. |
| **Per-family consent for model APIs** | `families.allow_external_models` (from each manifest; default **false**, true for synthetic data). The processor calls OpenAI only for consenting families; others are processed offline from their notes, even with `MOCK_MODELS=false`. In the pilot, only Zani's photos were approved for (and sent to) OpenAI. |
| **Family isolation in code** | DB helpers reject any family-scoped SQL that lacks `%(family_id)s`; API routes 404 on resources from another family; tests check retrieval never crosses families. |
| **Calibrated event-match threshold** | Our templated chunks make unrelated events of one family score up to 0.92, so the planned 0.85 would not discriminate. The measured duplicate scores 0.967; default set to **0.94** (configurable). See `docs/architecture.md`. |

---

## Credentials and security

- **Nothing secret is committed.** `.env` is gitignored; `.env.example` holds only defaults.
- **OpenAI key:** only needed with `MOCK_MODELS=false`. It reaches containers as an
  environment variable from `.env` or your shell, never baked into an image.
- **GCP:** the service-account key lives **outside the repo** (e.g.
  `~/.config/reminisce/gcp-key.json`). DVC on the host reads it via
  `GOOGLE_APPLICATION_CREDENTIALS`. Containers get no key in the default local run; with
  `docker-compose.gcp.yml` the key is mounted **read-only** at `/secrets/gcp-key.json` and
  `STORAGE_BACKEND=gcs` sends uploads to the bucket.
- **Cloud Run (M3):** no key file at all. The service account attached to the service
  provides credentials through Application Default Credentials; the same code works unchanged.
- **Local exposure:** Postgres and the data-processor are published on `127.0.0.1` only. The
  Python services run as uid 1000 and nginx uses the unprivileged image; Postgres drops to its
  own `postgres` user.
- **Uploads:** photos must be JPG, PNG or WebP (≤ 15 MB) and voice notes MP3, M4A, WAV, WebM or
  OGG (≤ 25 MB), checked by extension and content type. Files are stored as
  `<family>/<sha256>.<ext>`; the client's file name is never used as a path.
- **SQL:** every query is parameterized; family-scoped helpers reject SQL without `%(family_id)s`.

---

## Evidence for Milestone 2

| Requirement | Where |
|---|---|
| Containerized services, uv + `pyproject.toml` + `uv.lock` each | `src/*/Dockerfile`, `src/*/pyproject.toml`, `src/*/uv.lock` |
| One-command pipeline | `make run` (`docker-compose.yml`) |
| Data versioning | DVC (`data/raw/real.dvc`, `data/cache/real.dvc`), `docs/data_versioning.md` |
| RAG: collection → chunking → embedding → pgvector | collector → processor `steps/` → `memory_chunks` |
| Retrieval flow, input → output | `docs/examples/retrieval_example.json` (`make demo`) |
| Sample input → output artifact | `docs/examples/sample_ingestion/` (`make export-sample`) |
| Logs | `docs/examples/logs/` (JSON lines from a full run) |
| App mock-up + working skeleton | `docs/mockups/`, `src/frontend` ↔ `src/api-service` |
| Running instances | `docs/screenshots/` |
| Tests + CI | `make test` (73 tests, 90–96% line coverage per service), `.github/workflows/ci.yml` |

## Milestone 1 feedback addressed

- **Broader framing:** brain health across the cognitive spectrum; healthy users are the
  baseline and first real data; dementia remains the motivation.
- **Explicit evaluation with targets and dataset sizes:** [`docs/evaluation_plan.md`](docs/evaluation_plan.md).
- **TF guidance:** photos + voice only (no video); voice features from word timestamps;
  a high / medium / low **resonance** rating recorded on every baseline attempt;
  ≥ 3 distinct synthetic voices (we use 9); specific model names and owners in the diagram;
  pre- vs post-processing explained in `docs/architecture.md`; DVC explained above.

## Next steps (Milestones 3–5)

- **Recall model:** half-life regression on `recall_attempts`, trained on Vertex AI, tracked
  in Weights & Biases; method validated on the Duolingo spaced-repetition dataset.
- **Simulated patients** from `data/ground_truth`, including forgetting rules the model does not assume.
- **Adaptive session:** pick memory and hint level from predicted recall; each LLM step sees only
  the target memory's verified facts plus a short summary of the last session.
- **Cloud:** Cloud Run for the API and processor (Vertex AI Pipelines reuse `steps/`), Cloud SQL
  for Postgres, GCS for uploads, Cloud Logging for the JSON logs.
- **Privacy:** local `faster-whisper` transcription so real voice notes never leave our infrastructure.
- **M4–M5:** design doc, ≥ 70 % coverage, Kubernetes with manual scaling, CI/CD on merge to
  `main`, and retraining gated on the evaluation targets.
