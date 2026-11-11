# Architecture

```mermaid
flowchart TB
    FE["frontend (React, nginx :3000)"] -->|"/api/* (same origin)"| API["api-service (FastAPI :8000)"]
    API -->|"family-scoped SQL<br/>+ pgvector search"| PG[("Postgres 17 + pgvector")]
    API -->|"save file"| ST[("storage: local disk or GCS")]
    API -->|"POST /process/{id}"| PROC["data-processor (:8100)"]
    COL["data-collector (one-shot)"] -->|"pending media_items<br/>pipeline_runs"| PG
    PROC -->|"read pending items, write graph"| PG
    PROC --> M["models.py: whisper-1 · gpt-5-mini · bge-small-en-v1.5"]
    M <-->|"replay / record"| C[("data/cache")]
```

Three layers: a **one-shot collector** that registers data, a **processor** that turns
registered items into the graph, and an **API** that is the only thing the browser talks to.
Postgres is the only stateful service; everything else can be restarted or scaled freely.

## One upload, end to end

A relative adds a photo of the citizenship ceremony with notes and a voice note.

1. **Browser → nginx → api-service.** The form posts multipart data to
   `/api/families/fam-okafor/uploads`. nginx strips `/api` and forwards to the API.
2. **api-service (`uploads.py`).** Checks the family exists, each file has an allowed
   extension and a matching content type and is under the size limit, and the date format is
   valid. Saves both files with `storage.save()` (content-addressed: `<family>/<sha256>.<ext>`,
   local disk or GCS; the client's file name is never used). Inserts
   two `media_items` rows (`status = pending`, `source = upload`, the voice note's
   `parent_media_id` = the photo) with the notes stored **verbatim** in `family_notes`. Commits,
   then calls `POST data-processor:8100/process/{photo_id}` and returns `202` with the item id.
   If the processor is down, the item simply stays `pending` and is picked up by the next
   startup batch.
3. **data-processor (`orchestrator.py`).** In a background task, marks the items
   `processing` and runs the steps below in **one transaction** while holding a per-family
   Postgres advisory lock.
4. **Steps** (each a pure function in `steps/`):
   - `transcribe` → whisper-1 verbose JSON → speech rate, pause count, mean/max pause, low-confidence flag → `transcripts`
   - `describe` → gpt-5-mini scene description (setting, activities, objects, people count, era, mood only) → `scene_descriptions`
   - `extract` → gpt-5-mini merges notes + transcript + scene into an `ExtractedEvent` with a
     claimed source per value; **code** then assigns provenance → `facts`
   - `resolve` → names to family members ("Grandpa Joe" → Joseph Russo); unknown names become
     people with `needs_confirmation`
   - `link` → is this an event we already have? If so, attach the media and flag disagreeing facts
   - `chunk` → rebuild the event's chunk text, embed it, upsert `memory_chunks`
5. **Done.** Items become `done` (or `failed` with the error). The browser has been polling
   `GET /families/{id}/media/{id}/status` and now shows "Memory added"; the Memory Graph tab
   shows the event with ✓ / ○ / ! badges.

The startup batch (after `make run`) runs exactly the same `process_item` function for
every item the collector registered.

## Pre-processing, processing, post-processing

| Stage | Where | What happens | Why |
|---|---|---|---|
| **Pre-processing** | data-collector, `uploads.py` | Schema validation (pydantic); cross-field checks (people exist, dates inside lifetimes, plausible ages, files exist); **consent** (`consent: true` required for real items); **hashing** (sha256 → idempotent registration); **metadata normalization** (synthetic `family.json` and real `manifest.yaml` both become one `FamilyNotes` shape with uploader, relationship, date, place, people) | Bad or unconsented data never enters the graph; re-runs never duplicate anything; downstream code sees one format |
| **Processing** | data-processor `steps/transcribe`, `describe`, `extract` | Unstructured inputs (audio, pixels, free text) become structured records: transcript + voice features, scene fields, an extracted event | The model calls, isolated behind `models.py` |
| **Post-processing** | data-processor `steps/extract` (provenance), `resolve`, `link`, `chunk` | **Provenance assignment** (verified only if supported by the family's own words); **entity resolution**; **event linking + conflict detection**; **chunking + embedding** | Turns model output into a trustworthy graph: separates fact from guess, merges duplicates, flags disagreements, makes it searchable |

## Provenance rules (the core safety principle)

- `facts.source ∈ {family_upload, transcript, vlm, llm_inferred}`; a database CHECK
  constraint makes `verified = true` impossible unless `source = 'family_upload'`.
- The uploader's structured fields (date, place, people) become verified facts directly.
- For every value the LLM extracts, code checks the family's text: verbatim (after
  normalization) or all content words present → `family_upload`, verified. Otherwise it
  becomes `transcript` / `vlm` (if that input supports it and the LLM said so) or
  `llm_inferred`, all unverified. An LLM claiming "family_notes" for something the family
  never wrote is downgraded.
- Two verified facts for the same field that disagree (e.g. date 1992 vs 1993) share a
  `conflict_group`. Both are shown; nothing is resolved automatically.
- The baseline hint ladder uses only verified facts that are not in a conflict.

## Consent for external model APIs

`families.allow_external_models` records whether a family agreed to have its photos, voice
notes and notes sent to OpenAI. It comes from the real-data manifest (default `false`) and is
`true` for synthetic families. `models.offline()` treats a non-consenting family exactly like
mock mode (recorded output if any, else a stub), so `MOCK_MODELS=false` alone can never send
their data out. The functions default to `allow_external=False`, so a new caller that forgets
the flag stays offline. Tests check that no API client is created without consent.

## Retrieval

`POST /retrieve {family_id, query, k}` embeds the query with the same model as the chunks and
runs:

```sql
SELECT mc.event_id, e.title, mc.chunk_text, 1 - (mc.embedding <=> $query) AS score
FROM memory_chunks mc JOIN memory_events e ON e.id = mc.event_id
WHERE mc.family_id = $family_id
ORDER BY mc.embedding <=> $query
LIMIT $k;
```

One event = one chunk, built from a fixed template (version `event-v2`, `steps/chunk.py`): title,
verified facts, the summary labelled `Summary (model-written, unverified):`, place, life
period, people, then each scene description labelled `Scene (unverified):`.

The life period comes from the focal person's age at the event (`steps/chunk.py`): under 18
is childhood, under 35 young adult, otherwise midlife, except that midlife events from the
last 10 years are "recent". Age is checked first: for a 20-year-old focal person every memory
is within the last 10 years, so checking recency first would label them all "recent".
Example output: `docs/examples/retrieval_example.json`.

## Calibrating the event-match threshold

Linking requires shared people, compatible dates (years within 2) **and** cosine similarity
of the draft chunk to an existing event's chunk at or above `EVENT_MATCH_THRESHOLD`. We
measured the best-match similarity of every upload during full runs (chunk template `event-v2`):

| Run | True duplicate (citizenship, two relatives) | Highest similarity between *different* events |
|---|---|---|
| Mock (deterministic stubs) | 0.974 | 0.921 |
| Real models (whisper-1, gpt-5-mini) | 0.966 | 0.914 |
| Real team data (11 memories, mock mode) | — (no duplicate uploads) | 0.876 |

The fixed chunk template ("Title: … Verified facts: …") makes every pair of chunks look
alike, so the originally planned 0.85 would not separate anything on its own; only the
people and date rules were preventing false merges. We set the default to **0.94**, between
the two groups in both runs.

The real team data confirmed why this matters. The focal person is listed in every real
memory, so the shared-people rule always passes, and three of Raadhay's memories fall in
the same few months, so the date rule passes too. Two of them, a last hangout with
friends and college move-in **one day later**, score 0.858: at 0.85 they would have been
wrongly merged into one memory. At 0.94 the nearest real pair (0.876) is well below. (In
mock mode the real chunks share a placeholder scene line, which inflates these numbers
slightly.) This is a small sample (one true duplicate), so the threshold
is configurable and should be re-checked as more real data arrives (M3).

### Re-checking it with labeled pairs (Milestone 3)

Generated datasets label same-event pairs (should merge) and near-miss pairs (two different
memories with the same people and place, 1–2 years apart: must not merge).
`make calibrate` builds both uploads' draft chunks with the processor's own steps and asks
`link.choose_event` whether they merge at each threshold from 0.85 to 0.99
([`docs/examples/threshold_calibration.md`](examples/threshold_calibration.md)).

On the real `v2` dataset (gpt-5-mini text; 9 same-event pairs, 9 near-miss pairs, 945 other
pairs), similarity does not separate the two groups. Same-event pairs score 0.864–0.974 and
near-miss pairs 0.897–0.962. At 0.94: 6 of 9 same-event pairs merge, 3 of 9 near-misses merge
wrongly, and no ordinary pair merges (ordinary pairs are safe from 0.92 up). The only
threshold with no false merge, 0.97, merges just 1 of 9 duplicates.

The date rule is the better lever. Every near-miss pair is 2 years apart, while the
same-event pairs that disagree are 1 year apart. With "within 1 year when both dates are
year-precise or finer", near-miss false merges drop from 3 to 1 at 0.94, and same-event merges
stay at 6. The one left is a "1970s" vs "1972" pair, where the decade keeps the 2-year rule.
"Same year" also drops near-misses to 1, but it loses a same-event pair whose relatives
disagree by a year (the conflict-detection case), so it would hide conflicts.

Caveats: near-misses in this dataset are always 2 years apart (the planner tries ±2 first), so
real near-misses one year apart, like consecutive summers, would still get through; and the
processor ran in mock mode for this analysis. Neither the threshold nor the date rule has
changed.

## What happens when something fails

| Failure | Behaviour |
|---|---|
| Postgres down | API `/health` returns 503 (Docker/Kubernetes stop routing to it); requests fail with 500; nothing is half-written because every upload is one transaction |
| Processor down | Uploads are saved and stay `pending`; the UI says so; the next processor start processes them |
| A model call fails / bad file | That item is `failed` with the error text; the batch continues; re-running the collector resets `failed` items to `pending` |
| No OpenAI key | Mock mode (the default) replays recorded outputs or deterministic stubs |
| Invalid synthetic/real data | The collector exits 1 with every problem listed; compose never starts the processor |

## Ready for Milestones 3–5

- `steps/` are pure functions → Vertex AI Pipeline components.
- JSON logs on stdout → Cloud Logging. All configuration from env vars → Cloud Run / Kubernetes.
- `storage.py` has a GCS backend (Cloud Run has no persistent disk).
- Services are stateless; health endpoints exist for probes; the processor's advisory lock
  keeps linking correct with several replicas.
- `recall_attempts` already collects outcome, hint level and resonance for the recall model.
