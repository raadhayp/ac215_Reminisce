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
| `hints.py` | The fixed 4-level hint ladder, built only from verified, non-conflicting facts. |
| `deps.py` | Pooled connection per request and the family check every `/families/{id}/...` route uses. |

Every route under `/families/{family_id}/` returns 404 for a family that does not exist or a
resource that belongs to another family.

Run alone (after the processor has built the graph):

```bash
docker compose up api-service      # http://localhost:8000/docs
```

Tests: `uv run pytest` (integration tests use the `reminisce_test` database).
