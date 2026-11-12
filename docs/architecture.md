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
| **Pre-processing** | data-collector, `uploads.py` | Schema validation (pydantic); cross-field checks (people exist, dates inside lifetimes, plausible ages, files exist); **consent** (`consent: true` required for real items); **hashing** (sha256 + uploader → idempotent registration; the same file from another relative is their own upload); **metadata normalization** (synthetic `family.json` and real `manifest.yaml` both become one `FamilyNotes` shape with uploader, relationship, date, place, people) | Bad or unconsented data never enters the graph; re-runs never duplicate anything; downstream code sees one format |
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

Linking requires shared people, compatible dates **and** cosine similarity of the draft chunk
to an existing event's chunk at or above `EVENT_MATCH_THRESHOLD`. (Dates were "years within
2" in Milestone 2; since Milestone 3 they are "within 1 year when both dates are a year or
finer", see below.) We measured the best-match similarity of every upload during full runs
(chunk template `event-v2`):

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
memories with the same people and place, 1 or 2 years apart (the planner tries 2 first, and in
v2 every one is 2 years apart): must not merge).
`make calibrate` builds both uploads' draft chunks with the processor's own steps and asks
`link.choose_event` whether they merge at each threshold from 0.85 to 0.99
([`docs/examples/threshold_calibration.md`](examples/threshold_calibration.md)).

On the `v2` dataset from the real-model run (gpt-5-mini text; 9 same-event pairs, 9 near-miss pairs, 945 other
pairs):

- **Similarity alone cannot separate same-event from near-miss pairs.** Same-event pairs score
  0.864–0.974 and near-miss pairs 0.897–0.962. The ranges overlap, so any threshold either
  misses duplicates or merges near-misses. Ordinary pairs never merge from 0.92 up.
- **A false merge is worse than a missed one.** A wrong merge mixes two memories' facts into
  one event, and can flag conflicts between facts that never disagreed. A missed link only
  leaves two events that a family can join later. So `EVENT_MATCH_THRESHOLD` stays at 0.94.
- **Dates do the separating.** Since Milestone 3, two dates that are both a year or finer must
  be within 1 year. Relatives who disagree by a year, like the 1992/1993 citizenship, still
  link and are flagged. A decade keeps the 2-year tolerance. At 0.94 this keeps 6 of 9
  duplicates linked and cuts near-miss false merges from 3 of 9 to 1 of 9 (the one left is a
  "1970s" vs "1972" pair). "Same year" would lose the year-conflict case.
- **That gain is partly by construction.** Every generated near-miss is exactly 2 years apart
  (the planner tries 2 years first), so a 1-year rule blocks them by design. Real near-misses
  one year apart, like consecutive summers, would still link. The next generated dataset varies
  the gap from 0 to 3 years.

The analysis ran the processor's steps in mock mode (extraction from the notes, a stub scene
line), so real-model chunk text will differ somewhat.

### Same photo, two relatives

Media items are unique on (family, file sha256, uploader). Re-registering a file is a no-op,
but the same photo from another family member is a new item with their own notes. (Until
Milestone 3 the key was only (family, sha256), which silently dropped the second relative's
notes.) The processor stores a perceptual hash (pHash, 64 bits) per photo, so re-saved,
resized or re-scanned copies also match (`PHASH_MAX_DISTANCE`, 6 bits):

- same photo + compatible dates → linked to the existing event; the new notes become that
  relative's facts, and disagreements are flagged as usual;
- same photo + dates too far apart → kept separate and logged as a candidate, because one
  photo can illustrate two different memories (a wedding photo shown again at an anniversary).

### Borderline pairs: logged, not acted on

Auto-linking is unchanged by all this. Pairs that were not linked but look close are written
to `duplicate_candidates` (family_id, event_a, event_b, similarity, signals, status,
decided_by, decided_at): similarity at or above `DUPLICATE_CANDIDATE_MIN` with a shared
person, or the same photo. Families can see them and decide through
`GET /families/{id}/duplicate-candidates` and
`POST /families/{id}/duplicate-candidates/{candidate_id}/decision` (same / different /
unsure). A decision changes nothing in the graph yet; it is labeled data for recalibrating
linking on real families. A pair decided "different" is never logged again.

The lower edge was chosen from data (`scripts/duplicate_candidate_report.py`, seed + v2
ingested with every pair at or above 0.85 logged):

| Edge | Seed: unrelated pairs | v2: pairs logged | v2: unrelated | v2: near-miss | Most in one family |
|---|---|---|---|---|---|
| 0.88 | 4 | 87 | 77 | 8 | 9 |
| 0.90 | 2 | 26 | 19 | 7 | 4 |
| **0.92** | **0** | **5** | **2** | **3** | **1** |

At 0.92 an unrelated pair is rare (2 in 30 generated families, none in the seed set), and a
third of the near-misses reach a family for a decision. It catches none of the 3 missed
duplicates, which score below it: for now the log mostly guards against wrong merges rather
than recovering missed links.

### Milestone 4 plan: three bands

Once the review UI exists, linking moves to three bands: **auto-link** when certain (high
similarity, same people, compatible dates, or the same photo), **ask the family** in the
middle band, and **keep separate** below it. Family decisions recalibrate the band edges.
A link never overwrites facts (each relative's account stays a separate set of facts) and can
be undone.

## What happens when something fails

| Failure | Behaviour |
|---|---|
| Postgres down | API `/health` returns 503 (Docker/Kubernetes stop routing to it); requests fail with 500; nothing is half-written because every upload is one transaction |
| Processor down | Uploads are saved and stay `pending`; the UI says so; the next processor start processes them |
| A model call fails / bad file | That item is `failed` with the error text; the batch continues; re-running the collector resets `failed` items to `pending` |
| No OpenAI key | Mock mode (the default) replays recorded outputs or deterministic stubs |
| Invalid synthetic/real data | The collector exits 1 with every problem listed; compose never starts the processor |

## Milestone 3 additions

- `recall-service` (`src/model-deploy`, port 8200) serves the recall model. api-service calls it
  for `/adaptive/next-cue` and `/recall-predictions`, and falls back to the baseline if it is
  down ([`api.md`](api.md)).
- The session simulator and `model-training` train the model offline from hidden ground truth;
  the Vertex AI pipeline runs the same steps ([`m3_results.md`](m3_results.md)).
- The same containers run on Cloud Run with Cloud SQL ([`deployment.md`](deployment.md)). JSON
  logs feed Cloud Logging ([`monitoring.md`](monitoring.md)). All configuration comes from env
  vars, and `storage.py` has a GCS backend.
- Services are stateless; health endpoints exist for probes; the processor's advisory lock
  keeps linking correct with several replicas (ready for Kubernetes in Milestone 5).
- `recall_attempts` collects outcome, hint level and resonance. The simulator writes the same
  shape, and the pilot follow-up session will write the first real rows.
