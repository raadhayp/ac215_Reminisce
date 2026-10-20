# Milestone 2 walkthrough (study guide for the Q&A)

Plain-language tour of the repo. For each service: what it does, why it exists, the one file
to open first, and how to run it alone. Then likely questions with short answers.

## The big picture in one paragraph

Families upload a photo, a few sentences, and maybe a voice note. A **collector** checks and
registers the files. A **processor** asks models to transcribe the voice note and describe the
photo, asks an LLM to structure everything into one memory, then **decides in code** which
details are verified (only what the family wrote), figures out who is who, merges duplicate
uploads of the same event, flags disagreements, and stores one searchable text chunk per
memory with an embedding. An **API** serves the graph, search and a baseline recall session to
a **React app**. Postgres (with pgvector) holds everything.

## Service by service

### postgres (`db/init.sql`)
- **What:** the memory graph as relational tables plus vector embeddings.
- **Why:** one database for facts and vectors means one `family_id` filter isolates everything.
- **Open first:** `db/init.sql` — read the `facts` table and its CHECK constraint.
- **Run alone:** `docker compose up -d postgres` then
  `docker compose exec postgres psql -U reminisce -d reminisce -c '\dt'`.

### data-collector (`src/data-collector/`)
- **What:** one-shot job: load synthetic + real data → validate → enforce consent → upsert
  families/people → register each file as a `pending` media item → record the data version.
- **Why:** bad or unconsented data must be stopped before any model sees it; registration
  must be idempotent so re-running never duplicates.
- **Open first:** `main.py` (the whole job on one screen), then `validate.py`.
- **Run alone:** `docker compose run --rm data-collector`.

### data-processor (`src/data-processor/`)
- **What:** turns pending items into events, facts, people and chunks.
- **Why:** this is the RAG ingestion pipeline: unstructured → structured → embedded.
- **Open first:** `orchestrator.py::process_upload` (reads top to bottom: transcribe,
  describe, extract, resolve, link, chunk),
  then `steps/extract.py` (provenance) and `models.py` (every model call + mock mode).
- **Run alone:** `docker compose up data-processor` (runs the batch, then serves :8100).

### api-service (`src/api-service/`)
- **What:** REST API for the app: families, people, memories, uploads, media, retrieval,
  baseline sessions, latest pipeline run.
- **Why:** the browser must never touch the database or the processor directly.
- **Open first:** `main.py` (routes), `retrieval.py` (the RAG query), `hints.py` (baseline),
  `uploads.py` (file checks).
- **Run alone:** `docker compose up api-service`, then http://localhost:8000/docs.

### frontend (`src/frontend/`)
- **What:** four tabs: Upload, Memory Graph, Search, Session (baseline preview).
- **Why:** the minimal app skeleton that exercises every backend path.
- **Open first:** `src/App.jsx`, `src/api.js` (all calls), `src/tabs/GraphTab.jsx`.
- **Run alone:** `cd src/frontend && npm ci && npm run dev` (proxies `/api` to :8000).

### common (`src/common/reminisce_common/`)
- **What:** shared config, DB helpers, JSON logging, embeddings, schemas, storage.
- **Open first:** `db.py` — note that family-scoped helpers refuse SQL without `%(family_id)s`.

## Likely questions

**How do containers get credentials without secrets in the repo?**
Through environment variables and mounted files, never through code or images. `.env` is
gitignored; compose passes its values as env vars. The OpenAI key is only needed with
`MOCK_MODELS=false`. For GCP, the service-account key file lives outside the repo
(`~/.config/reminisce/gcp-key.json`); `docker-compose.gcp.yml` mounts it **read-only** at
`/secrets/gcp-key.json` and sets `GOOGLE_APPLICATION_CREDENTIALS`, which Google's libraries
read automatically. On Cloud Run there is no key file at all: the attached service account
provides credentials (Application Default Credentials).

**Why DVC, and what does it track?**
Real photos of real people must not be in git, but we still need to know exactly which data
produced a result. DVC stores real media (`data/raw/real`) and the model outputs about it
(`data/cache/real`) in our GCS bucket and commits only a small pointer file with a hash.
Synthetic data stays in git because it is fake, small and graders need it.

**What is the data version?**
`syn-<hash of all synthetic files>+real-<DVC hash or none>`, computed by the collector,
stored in `pipeline_runs`, and shown in the app footer. Every event, fact and chunk points to
its pipeline run, so any memory traces back to data version, git commit and model IDs.

**Why one memory event = one chunk?**
People ask about memories ("the wedding"), so a memory is the right retrieval unit.
Token-window chunking would cut a memory in half and mix the end of one memory with the start
of another. Our chunks are short (a few hundred tokens), so one per event fits easily.

**Why pgvector instead of ChromaDB?**
One stateful service instead of two (half the setup, backups and Kubernetes StatefulSets).
Cloud SQL supports pgvector, so M3/M5 use the same schema managed. And facts and vectors
live in the same rows, so the same `WHERE family_id = …` filter isolates vector search.

**How are families isolated?**
Three layers: (1) every family table has `family_id`; (2) `reminisce_common/db.py` refuses any
family-scoped query that does not use the `%(family_id)s` parameter; (3) every API route
under `/families/{id}/…` checks that the resource belongs to that family and returns 404
otherwise. `test_retrieve_never_crosses_families` and `test_family_scoping_returns_404` check it.

**Pre- vs post-processing?**
Pre: validation, consent, hashing, metadata normalization (collector and upload endpoint).
Processing: transcription, scene description, extraction (the model calls).
Post: provenance assignment, entity resolution, event linking and conflict detection,
chunking and embedding. Table in `docs/architecture.md`.

**What happens if Postgres is down?**
The collector cannot start (compose waits for the health check). The API's `/health` returns
503, so an orchestrator stops sending it traffic. Uploads fail cleanly; nothing is half
written because each upload is processed in one transaction.

**How does mock mode work?**
`MOCK_MODELS=true` (the default). Each model call computes a key from its exact input (file
hash or JSON of the inputs) + step + model ID. If a recorded real response exists in
`data/cache/`, it is replayed; otherwise a deterministic stub is returned (for synthetic audio,
the known script with realistic word timings). With `MOCK_MODELS=false` real responses are
recorded, which is how `data/cache/synthetic/` was made.

**What is verified vs unverified, and why?**
Verified = supplied by a family member (their structured fields, or a value their own words
support). Everything from the transcript, the vision model or LLM inference is unverified and
never overwrites a family fact. Models are wrong in ways families are not: in our own run the
vision model dated a 1992 photo to "2000s or 2010s" and whisper heard "jollof" as "Jolliffe".
Later, hints may only use verified facts, so the system never tells someone something false
about their own life.

**How does the processor decide two uploads are the same event?**
Same family, at least one shared person, compatible dates (years within 2) and cosine
similarity ≥ 0.94 between the new upload's draft chunk and the event's chunk. We measured the
threshold: true duplicates scored 0.967–0.974, different events at most 0.923.

**How are "Grandpa Joe" and "Joseph" the same person?**
`steps/resolve.py`: drop honorifics ("Grandpa"), then try the full name, the first name, then a
nickname map (Joe → Joseph), within the same family only. Unknown names (e.g. "Nonno Vito")
become new people marked `needs_confirmation`. Every merge is logged.

**What does the API do and how does it talk to models and the frontend?**
The frontend calls `/api/...` on its own origin; nginx forwards to the API. The API embeds
search queries itself (same local bge-small model as the chunks), reads and writes Postgres,
saves uploads through `storage.py`, and calls the processor's `/process/{id}` for new uploads.
Only the processor calls OpenAI.

**Where are the tests and what do they cover?**
`make test`: 73 tests, 90–96% line coverage per service. Unit tests: schemas, validation,
consent, data version, voice features, provenance downgrade, entity resolution, conflicts,
chunk determinism, hint ladder. Integration tests (real Postgres): family isolation,
upload → process → event, upload type and size checks, conflict and alias cases end to end,
failures don't stop the batch.
CI runs the same on every push.
