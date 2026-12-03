# api-service

FastAPI gateway between the React frontend and everything else. The browser reaches it only
through nginx at `/api`. It reads the memory graph from Postgres, embeds search queries,
saves uploads to storage, and asks the data-processor to process them. Interactive docs:
http://localhost:8000/docs.

| File | Role |
|---|---|
| `main.py` | App setup, `/health`, `/runs/latest`, families, people, memories. |
| `queries.py` | Family-scoped read queries; groups facts into verified / unverified / conflicts. |
| `retrieval.py` | `POST /retrieve`: embed the query, cosine search in `memory_chunks` for one family. |
| `uploads.py` | `POST .../uploads` (type and size checks, `storage.save`, notify the processor) and media serving. |
| `duplicates.py` | `GET .../duplicate-candidates` and `POST .../duplicate-candidates/{id}/decision`: possible duplicates logged by the processor, and the family's same / different / unsure decision. |
| `sessions.py` | Baseline next cue, sessions and recall attempts (`outcome`, `resonance`). |
| `adaptive.py` | `GET .../recall-predictions` and `GET .../adaptive/next-cue`: asks recall-service for every memory's p, then `reminisce_common.policy` picks the cue (falls back to the baseline order if recall-service is down). |
| `hints.py` | The fixed 4-level hint ladder, built only from verified, non-conflicting facts. |
| `review.py` | `GET .../review` (the family review queue) and the review writes: confirm / reject / unsure a model fact, undo it, confirm or merge a person the pipeline created. |
| `media_flags.py` | `GET .../media-flags` and `POST .../media-flags/{id}/decision`: photos whose voice note may belong to another photo, marked `ok` or `wrong`. |
| `schedule.py` | Planned practice sessions and the suggested next date (`.../schedule`). |
| `clinician.py` | `GET .../progress` and `GET .../memories/{id}/history`: practice report cards scored with `reminisce_common.scoring`. |
| `chat.py` | `POST .../chat` (Ask): grounded answers over the family's retrieved memories, with citations. |
| `prompts/chat_v1.md` | The Ask system prompt. |
| `deps.py` | Pooled connection per request and the family check every `/families/{id}/...` route uses. |

Every route under `/families/{family_id}/` returns 404 for a family that does not exist or a
resource that belongs to another family.

Run alone (after the processor has built the graph):

```bash
docker compose up api-service      # http://localhost:8000/docs
```

## Environment variables

| Variable | Use |
|---|---|
| `POSTGRES_*` | the database |
| `API_PORT` | HTTP port (container start command) |
| `EMBEDDING_MODEL` | query embeddings for `/retrieve` (the same model as the chunks) |
| `PROCESSOR_URL` | the data-processor, told about each new upload |
| `PROCESSOR_AUDIENCE` | Cloud Run only: audience of the ID token sent to the private processor (empty = no token) |
| `MOCK_MODELS`, `OPENAI_API_KEY` | `true` (default) or an empty key = Ask never calls OpenAI |
| `CHAT_MODEL` | the Ask model (empty = never call a model) |
| `CHAT_TOP_K`, `CHAT_MIN_SCORE` | Ask retrieval: memories retrieved (5) and the score floor (0.62) |
| `CACHE_DIR` | recorded Ask answers replayed when no model is called |
| `RECALL_SERVICE_URL`, `RECALL_TIMEOUT_S` | recall-service for adaptive cues |
| `ADAPTIVE_START_LEVELS` | `zero` (default: every adaptive cue starts at the open prompt) or `spec` |
| `BASELINE_SEED` | seed of the baseline's fixed memory order |
| `STORAGE_BACKEND`, `UPLOAD_DIR`, `GCS_BUCKET` | where uploads are saved |
| `SYNTHETIC_DIR`, `GENERATED_DIR`, `REAL_DIR` | where media files may be served from |
| `PUBLIC_DEMO` | `true` = uploads, fact review and undo, person confirm and merge, duplicate and media-flag decisions return 403 |
| `LOG_DIR`, `LOG_LEVEL`, `GCP_PROJECT` | logs (the project fills the Cloud Trace field) |

Defaults are in `.env.example`; docker compose passes them in.

Tests: `uv run --frozen pytest` from this folder (integration tests use the `reminisce_test`
database), or `make test`.
