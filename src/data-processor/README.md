# data-processor

Turns pending uploads into the family-verified memory graph. On startup it processes every
`pending` item the collector registered (the batch), then serves:

| Endpoint | Purpose |
|---|---|
| `GET /health` | Ready once the startup batch is done; returns batch counts. |
| `POST /process/{media_item_id}` | Process one new upload in the background (202). Called by api-service. |

## Steps (one pure module each, reused as Vertex AI Pipeline steps in Milestone 3)

| Module | Step | Output |
|---|---|---|
| `steps/transcribe.py` | whisper-1 transcript with word timestamps → speech rate, pauses, confidence | `transcripts` |
| `steps/describe.py` | gpt-5-mini scene description (scene fields only, no names or dates) | `scene_descriptions` (unverified) |
| `steps/extract.py` | gpt-5-mini event extraction, then **provenance in code** | `facts` |
| `steps/resolve.py` | Rule-based entity resolution (aliases, honorifics, nickname map) | `people`, `event_people` |
| `steps/link.py` | Link to an existing event (people overlap + cosine ≥ 0.94 + dates within 1 year, or the same photo + compatible dates), flag conflicts, log borderline pairs | `event_media`, `facts.conflict_group`, `duplicate_candidates` |
| `steps/photo_hash.py` | Perceptual hash (pHash) of each photo, to spot the same picture re-uploaded | `media_items.phash` |
| `steps/chunk.py` | One event = one chunk, deterministic template, then embed | `memory_chunks` |

`models.py` holds every model call (`transcribe`, `describe_photo`, `extract_event`) with
mock mode: replay a recorded response from `data/cache/`, else a deterministic stub.
`orchestrator.py` does all database reads and writes around the steps: one transaction per
upload, a per-family advisory lock, and a failed item never stops the batch.

## Run alone

```bash
docker compose up -d postgres && docker compose run --rm data-collector
docker compose up data-processor          # batch, then serves on :8100
```

Tests: `uv run pytest` (unit tests need nothing; integration tests need Postgres).
