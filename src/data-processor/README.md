# data-processor

Turns pending uploads into the family-verified memory graph. On startup it processes every
`pending` item the collector registered (the batch), then serves:

| Endpoint | Purpose |
|---|---|
| `GET /health` | Ready once the startup batch is done; returns batch counts. |
| `POST /process/{media_item_id}` | Process one new upload in the background (202). Called by api-service. |

## Steps (one pure module each)

| Module | Step | Output |
|---|---|---|
| `steps/transcribe.py` | `TRANSCRIBE_MODEL` transcript with word timestamps → speech rate, pauses, confidence | `transcripts` |
| `steps/describe.py` | `VLM_MODEL` scene description (scene fields only, no names or dates) | `scene_descriptions` (unverified) |
| `steps/extract.py` | `EXTRACTION_MODEL` event extraction, then **provenance in code** | `facts` |
| `steps/resolve.py` | Rule-based entity resolution (aliases, honorifics, nickname map) | `people`, `event_people` |
| `steps/link.py` | Link to an existing event (people overlap + cosine ≥ `EVENT_MATCH_THRESHOLD` (0.94) + dates within 1 year, or the same photo + compatible dates), flag conflicts, log borderline pairs | `event_media`, `facts.conflict_group`, `duplicate_candidates` |
| `steps/photo_hash.py` | Perceptual hash (pHash) of each photo, to spot the same picture re-uploaded | `media_items.phash` |
| `steps/media_check.py` | Does a voice note describe its photo? Within one family, two photos are a suspected swap when their voice notes fit each other's photos better than their own, by `MEDIA_MISMATCH_MARGIN`. A flag decides nothing: the photo goes on the family's review list | `media_flags` |
| `steps/chunk.py` | One event = one chunk, deterministic template, then embed | `memory_chunks` |

`models.py` holds every model call (`transcribe`, `describe_photo`, `extract_event`) with
mock mode: replay a recorded response from `data/cache/`, else a deterministic stub.
`orchestrator.py` does all database reads and writes around the steps: one transaction per
upload, a per-family advisory lock, and a failed item never stops the batch. `main.py` is the
HTTP service; `batch.py` is the Cloud Run Job entry point (`PROCESSOR_MODE=batch`: process every
pending item, then exit).

## Run alone

```bash
docker compose up -d postgres && docker compose run --rm data-collector
docker compose up data-processor          # batch, then serves on :8100
```

## Environment variables

| Variable | Use |
|---|---|
| `POSTGRES_*` | the database |
| `MOCK_MODELS`, `OPENAI_API_KEY` | replay recorded responses (default) or call OpenAI |
| `TRANSCRIBE_MODEL`, `VLM_MODEL`, `EXTRACTION_MODEL` | model IDs (also part of the cache key) |
| `EMBEDDING_MODEL` | chunk embeddings (must match `vector(384)`) |
| `EVENT_MATCH_THRESHOLD`, `DUPLICATE_CANDIDATE_MIN`, `PHASH_MAX_DISTANCE` | linking and duplicate rules |
| `MEDIA_MISMATCH_MARGIN` | how much better the swapped pairing must fit before a photo is flagged (default 0.02) |
| `CACHE_DIR` | recorded model responses |
| `SYNTHETIC_DIR`, `GENERATED_DIR`, `REAL_DIR`, `UPLOAD_DIR`, `STORAGE_BACKEND`, `GCS_BUCKET` | where media files may be read from |
| `PROCESSOR_PORT` | HTTP port (container start command) |
| `PROCESSOR_MODE` | `serve` (default) or `batch` |
| `STARTUP_BATCH` | `true` (default): drain pending uploads before serving. The cloud services set `false`: on Cloud Run the `data-processor-batch` job drains the backlog; new uploads are processed one by one through `POST /process` |
| `LOG_DIR`, `LOG_LEVEL` | logs |

Defaults are in `.env.example`; docker compose passes them in.

Tests: `uv run --frozen pytest` from this folder (unit tests need nothing; integration tests
need Postgres), or `make test`.
