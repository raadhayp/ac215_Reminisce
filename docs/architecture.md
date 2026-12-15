# Architecture

```mermaid
flowchart TB
    FE["frontend (React, nginx :3000)"] -->|"/api/* (same origin)"| API["api-service (FastAPI :8000)"]
    API -->|"family-scoped SQL<br/>+ pgvector search"| PG[("Postgres 17 + pgvector")]
    API -->|"save file"| ST[("storage: local disk or GCS")]
    API -->|"POST /process/{id}"| PROC["data-processor (:8100)"]
    COL["data-collector (one-shot)"] -->|"pending media_items<br/>pipeline_runs"| PG
    PROC -->|"read pending items, write graph"| PG
    PROC --> M["models.py: whisper-1 · gpt-6.1-terra · bge-small-en-v1.5"]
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
   - `describe` → gpt-6.1-terra scene description (setting, activities, objects, people count, era, mood only) → `scene_descriptions`
   - `extract` → gpt-6.1-terra merges notes + transcript + scene into an `ExtractedEvent` with a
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

One event = one chunk, built from a fixed template (version `event-v3`, `steps/chunk.py`): title,
verified facts, the summary labelled `Summary (model-written, unverified):`, place, life
period, people (a place or person no verified fact gives is marked `(unverified)`), then each
scene description labelled `Scene (unverified):`.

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
the two groups in both runs. Template `event-v3` adds "(unverified)" marks only for a
model-guessed place or people; the seed chunks are byte-identical, so the seed margins here
and for the Ask score floor (0.62) hold; generated and real families were not re-measured.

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

Status at the end of Milestone 4: the review UI exists (the Review view lists duplicate
candidates for a family decision), but decisions are only recorded. The three bands and
recalibration from decisions are still future work.

## Photo and voice check (Milestone 4)

In the pilot, two photos had each other's voice notes and nothing noticed. After describing a
photo and transcribing its voice note, the processor embeds the scene description and the
family's words about the photo (transcript plus notes) and compares them with the family's
other photos (`steps/media_check.py`). The test is relative: two photos of one family are a
suspected swap when exchanging their voice notes raises the summed cosine by more than
`MEDIA_MISMATCH_MARGIN` (0.02). Both photos get a `media_flags` row; the family marks each ok
or wrong in the Review view. The flag itself changes nothing in the graph; "wrong" detaches
the voice note from that memory ([`api.md`](api.md#photovoice-check-media-flags)). The check runs under the family
lock, so each pair is tested when the later of its two photos is processed, and the query
only reads photos of the same family.

`scripts/media_mismatch_report.py` chose the margin from recorded responses only (no API
call, no text printed). It scores every genuine photo/voice pair and, as negatives, every
swap of two photos inside the same family. The old absolute rule (cosine below 0.56) is shown
for comparison:

| | Genuine photos flagged | Swapped photos flagged | Swaps caught |
|---|---|---|---|
| Pilot, absolute 0.56 (before) | 11 / 50 | 148 / 200 | |
| Pilot, relative margin 0 | 4 / 50 | 196 / 200 | 98 / 100 |
| **Pilot, relative margin 0.02 (default)** | **2 / 50** | **188 / 200** | **94 / 100** |
| Pilot, relative margin 0.05 | 0 / 50 | 162 / 200 | 81 / 100 |
| Seed set (3 families), relative 0.02 | 0 / 12 | 36 / 36 | 18 / 18 |

So 1 in 25 genuine pilot photos is flagged (one pair) and about 19 in 20 swaps are caught,
including the pilot's known swap (gain 0.108). Comparing two pairings of the same photos and
voices cancels photos or voices that score high or low against everything, which is what made
the absolute threshold flag genuine photos. A simpler relative rule (flag a voice note that
fits any other family photo better than its own) was worse on the pilot: 6 / 50 genuine
photos flagged for 160 / 200 swapped ones at margin 0.03.

There is no absolute fallback for a photo with no other voiced photo in its family: a swap
needs two photos of the same family, and the later one is checked against the first, while
the absolute rule would have flagged about 1 in 5 genuine first photos. A voice note that
belongs to no photo of the family is not caught.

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
  the Vertex AI pipeline runs the same steps ([`m3_results.md`](history/m3_results.md)).
- Milestone 5 note: this diagram and this section predate GKE. From Milestone 5 the same
  containers run on a GKE cluster created by a Pulumi program, with Cloud Run kept as a manual
  fallback; see [`deployment.md`](deployment.md#kubernetes-gke-deployment--primary-from-milestone-5)
  and the [architecture figure](figures/architecture.png).
- The same containers run on Cloud Run with Cloud SQL ([`deployment.md`](deployment.md)). JSON
  logs feed Cloud Logging ([`monitoring.md`](monitoring.md)). All configuration comes from env
  vars, and `storage.py` has a GCS backend.
- Services are stateless; health endpoints exist for probes; the processor's advisory lock
  keeps linking correct with several replicas.
- `recall_attempts` collects outcome, hint level and resonance. The simulator writes the same
  shape, and the pilot follow-up wrote the first real rows
  ([`collection/followup_results.md`](collection/followup_results.md)).

## The RAG pipeline in eleven steps

What happens to one upload, from photo to searchable memory, in short. The detailed version is
[One upload, end to end](#one-upload-end-to-end) above.

**Pre-processing (data-collector)**

1. Validate each family's data: the uploader is a family member, dates are well formed and fall inside the lifetimes of the people mentioned, ages are plausible, narratives are non-empty, files exist.
2. Reject real uploads without consent.
3. Hash each file (re-running never duplicates an upload) and store the family's notes exactly as written.

**Processing (data-processor)**

4. Voice note: Whisper transcribes it with word timestamps; we compute speech rate and pauses.
5. Photo: gpt-6.1-terra describes the scene only. The schema has no fields for names, relationships or dates.
6. Extraction: gpt-6.1-terra merges notes, transcript and scene into one memory event, claiming a source for each field.

**Post-processing (data-processor)**

7. Provenance: code, not the model, decides what is verified. A value is verified only if the family's own notes support it. Everything else is stored as unverified.
8. Entity resolution: match people within the family by normalized name, aliases, nicknames and relationship. Unknown people are flagged for family confirmation.
9. Linking and conflicts: if the upload describes an existing memory, link it. If a detail disagrees with a verified fact, keep both and flag the conflict. Nothing is auto-resolved.
10. Chunking and embedding: one memory = one chunk, built from a fixed template, embedded locally, and stored in pgvector.

**Retrieval (api-service)**

11. A question is embedded with the same model, compared by cosine similarity against that family's chunks only, and the top matches are returned with their scores and exact chunk text.

Example from `make demo`, Okafor family, query "when did Grace become an American citizen?":

| Rank | Memory | Score |
|---|---|---|
| 1 | Mom becomes a citizen | 0.697 |
| 2 | Grace's nursing graduation | 0.579 |
| 3 | Night shifts at Ben Taub | 0.564 |

Full input → output for every family: [`examples/retrieval_example.json`](examples/retrieval_example.json).

## Reproducible ingestion

`make repro-check` ingests the seed set twice, each time into an empty database, with the real containers in mock mode. For all 24 memories, the chunk text is byte-identical and the embedding cosine is 1.000000 (the bar is 0.9999), and the text matches the committed baseline in [`examples/repro/chunk_hashes.json`](examples/repro/chunk_hashes.json). It holds because:

- **The chunk template is deterministic.** `reminisce_common/chunks.py` (shared by the processor and the API) sorts facts, people and scenes, so input order never changes the text. Its version (`CHUNK_STRATEGY_VERSION`, now `event-v3`) is stored with every chunk; changing the template means bumping it and refreshing the baseline (`make repro-check ARGS=--update-baseline`).
- **The embedding model is pinned and runs locally.** `BAAI/bge-small-en-v1.5` on ONNX via fastembed is baked into the image at build time, with no network call and no provider-side model update.
- **Model responses are cached by content hash.** Transcripts, scene descriptions and extractions are keyed by sha256 of the input plus the model ID, so re-ingesting replays the same outputs instead of sampling new ones.
- **Processing order is fixed.** Items are processed in registration order, and linking takes a per-family lock.

One known source of change: the "recent" life period is relative to today, so a memory can move from "recent" to "midlife" when a year passes, which changes its chunk. The check would flag it, and the fix is a baseline refresh. Re-recording the cached model responses changes the chunks too: the baseline was last refreshed after the seed set was re-recorded with gpt-6.1-terra on 2 December 2026 (the `event-v3` template left the seed chunks byte-identical).

## Schema overview

`db/init.sql` creates the Milestone 2 schema; later changes are idempotent migrations in `db/migrations/` (`IF NOT EXISTS`), applied in order by compose, the test reset, the Cloud Run `db-init` job and the GKE migration Job. Plain relational tables form the graph. Every table with family data has a `family_id` and an index on it.

- Graph: `families`, `people` (aliases, `needs_confirmation`), `memory_events`, `event_people`, `event_media`, `media_items` (family notes stored verbatim)
- Provenance: `facts(field, value, source, verified, conflict_group)`. Only `family_upload` facts may be verified; a CHECK constraint enforces it.
- Model outputs: `transcripts` (raw Whisper JSON + voice features), `scene_descriptions`
- Retrieval: `memory_chunks(event_id, embedding vector(384))` with an HNSW cosine index
- Sessions (training data for the recall model): `sessions`, `recall_attempts(hint_level, outcome, resonance)`
- Lineage: `pipeline_runs(data_version, git_commit, models, counts)`

Milestone 4 (`m4.sql`, `m4_a.sql`, `m4_b.sql`):

- Review: `fact_reviews` (a family member's confirm / reject / unsure / undo on one model fact, the audit trail); `facts.retired_at`, `retired_reason` (a fact kept for the record but no longer counted)
- Practice: `scheduled_sessions` (planned sessions), `recall_attempts.start_hint_level`
- Ask: `chat_messages`
- Photo/voice check: `media_flags`

Milestone 5 (`m5.sql`), accounts and private families:

- `families.is_private` (false for the seed and synthetic families, true for a family an account creates)
- `accounts(email, display_name, password_hash)`: the e-mail is unique and lower-case; the hash is `scrypt$n$r$p$salt$hash`, never the password
- `family_members(family_id, account_id, role)` with role `owner` or `member`
- `login_sessions(token_hash, account_id, expires_at)`: only the SHA-256 of the session token
- `login_failures(email, failed_at)`: failed logins, for throttling

Accounts, sessions and failures are not family data, so they have no `family_id` and are read with the explicitly named `*_global` database helpers.

## Design decisions (Milestone 2)

Milestone 3 decisions are in [`decisions_m3.md`](history/decisions_m3.md).

| Decision | Why |
|---|---|
| pgvector instead of ChromaDB (the course template uses ChromaDB) | One stateful service instead of two, which halves setup and backups now and Kubernetes work in M5. Cloud SQL supports pgvector, so the same schema runs managed in M3. Facts and embeddings live together, so one `family_id` filter isolates every query, including vector search. |
| Postgres tables as the graph | People, events, media and facts are simple joins; no graph database to learn or run. |
| One memory = one chunk | A memory is what someone actually asks about. Token-window chunks would split a memory and blend neighbours. |
| Verified facts only from families | Model outputs never overwrite family facts. Code decides provenance. Conflicts are flagged, never resolved. |
| Scene-only vision output | A model must never decide who is in a family photo. |
| Word timestamps for voice | Pauses, hesitations and speech rate carry signal that text does not. Descriptive only. |
| Mock mode | Graders without a key see the full system, and tests never call an API. |
| nginx `/api` proxy | No backend address is baked into the frontend, so the same build works locally, on Cloud Run and on Kubernetes. |
| Env-var configuration | No hosts, ports, buckets or model names in code, so the same images run anywhere. |
| Per-family consent for model APIs | `allow_external_models` comes from each family's manifest and defaults to false. The processor calls OpenAI only for families that opted in; others are processed from their notes alone. In the team pilot only Zani's photos were sent to OpenAI; all 10 pilot-batch participants opted in. |
| Family isolation in code | DB helpers reject family-scoped SQL without a `family_id` parameter, API routes 404 on another family's resources, and tests check that retrieval never crosses families. |
| Event-match threshold 0.94, measured; dates within 1 year | Our templated chunks make unrelated memories in one family score up to 0.92, so the planned 0.85 would have merged separate events. On labeled pairs, similarity cannot separate duplicates from near-misses, and a false merge (two memories' facts mixed) is worse than a missed link, so 0.94 stays and the date rule does the separating. Borderline pairs are logged for families to decide. Details in [Calibrating the event-match threshold](#calibrating-the-event-match-threshold). |

## Credentials and security

### Credentials and secrets

- Nothing secret is committed. `.env` is gitignored; `.env.example` holds only defaults.
- OpenAI key: only needed with `MOCK_MODELS=false`. It reaches containers as an environment variable from `.env` or your shell and is never baked into an image.
- GCP: the service-account key lives outside the repo (e.g. `~/.config/reminisce/gcp-key.json`). DVC on the host reads it through `GOOGLE_APPLICATION_CREDENTIALS`. The service account can only access our one bucket.
- Containers get no key in the default local run. With `docker-compose.gcp.yml`, the key is mounted read-only at `/secrets/gcp-key.json` and `STORAGE_BACKEND=gcs` sends uploads to the bucket.
- Cloud Run and Vertex AI: no key file at all. Each service, job and pipeline runs as its own service account (`reminisce-run`, `reminisce-train`) with least privilege (`reminisce-run` can read only `runtime/` and `models/` in the bucket), and secrets (`db-password`, `wandb-api-key`) come from Secret Manager. On GKE only api-service gets an OpenAI key, for Ask, with a daily cap on calls; Cloud Run has none.

### Security

**Accounts and access (Milestone 5).** Code in `src/api-service/auth.py` and `deps.py`; endpoints in [`api.md`](api.md#accounts-and-private-families-milestone-5).

- **Who sees a family.** A demo family (`families.is_private` false: the seed and synthetic families) is readable by anyone. A private family is readable only by its members; anyone else gets 404 on every `/families/{id}/...` route and on `POST /retrieve`, the same answer as for a family that does not exist, so its existence is not revealed. With `PUBLIC_DEMO=true`, only members may write, and only to their own private family.
- **Login.** Passwords are hashed with scrypt (n=2^14, r=8, p=1, a random 16-byte salt; Python's `hashlib`, no new dependency) and compared in constant time. An unknown e-mail is checked against a dummy hash, so it takes as long as a wrong password, and both get the same 401. Adding a member answers 202 whether or not the e-mail has an account.
- **Throttle.** After 10 failed logins for one e-mail within 15 minutes, that e-mail gets 429 until the window has passed. It is per e-mail, not per IP, so visitors behind one network (or the load balancer) never lock each other out.
- **Sessions.** A random 256-bit token; only its SHA-256 is stored (`login_sessions`), so a database leak does not hand out live sessions, logout deletes the row, and every api-service replica can check a session without a shared signing key. Sessions last 14 days; logging in deletes the account's expired ones.
- **Cookie.** HttpOnly (not readable from JavaScript), SameSite=Lax, Path=/. With `SESSION_COOKIE_SECURE=true` (GKE, served over HTTPS) it is also Secure and named `__Host-reminisce_session`, so the browser refuses it unless it is Secure and host-only, and a page on another `*.sslip.io` host cannot plant its own session cookie for this site.
- **Origin check.** A middleware in `main.py` refuses (403) any POST, PATCH or DELETE whose `Origin` names another host. SameSite=Lax alone does not cover `*.sslip.io`, which is not a public suffix, so other sslip.io hosts count as same-site. nginx passes the browser's host as `X-Forwarded-Host`; requests without `Origin` (curl, tests) are allowed.
- **Local ports.** Every host port (app 3000, API 8000, Postgres 5433, processor 8100, recall-service 8200) is published on `127.0.0.1` only. Locally `PUBLIC_DEMO=false`, so writes are open, and the families the collector loads (including any real pilot families) are demo families that need no login to read. To demo from another device, use an SSH tunnel rather than opening the ports.
- Uploads must be JPG, PNG or WebP photos (≤ 15 MB) or MP3, M4A, WAV, WebM or OGG voice notes (≤ 25 MB), checked by extension and content type. Photo bytes must also decode as JPEG, PNG or WebP (no other Pillow decoder ever runs on family photos); a photo over 40 megapixels is refused from its header, before decoding, since a small compressed file can declare a canvas that would need gigabytes of memory. Photos are re-encoded from pixels only, so EXIF data such as GPS is never stored. Files are stored as `<family>/<sha256>.<ext>`, never under the uploaded file name.
- Media is only read from the data folders (`UPLOAD_DIR`, `SYNTHETIC_DIR`, `GENERATED_DIR`, `REAL_DIR`) or our own bucket; any other stored path returns 404. The upload status endpoint reports "processing failed" without the processor's error text, which stays in the logs.
- nginx hides its version and sends `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, a `Content-Security-Policy` (same-origin scripts, styles and API calls only; `blob:` for photo and voice previews), a `Permissions-Policy` (microphone for this site only, no camera or location) and `Strict-Transport-Security` (browsers ignore it over plain http locally, and keep to HTTPS on the cloud host). `index.html` is sent with `Cache-Control: no-cache` so a new deploy is picked up; hashed `/assets/` files are cached for a year.
- Dependency audit (`pip-audit` on every `uv.lock`, `npm audit` on the frontend): the Python locks have no known vulnerabilities. `npm audit` reports 4 moderate issues, all in the ESLint toolchain (a ReDoS in `minimatch`). We leave them: ESLint runs only on our own source at build time and never ships in the nginx image, which serves static files, and the only fix npm offers is a major-version downgrade of ESLint.
- Containers run as non-root: the Python services as uid 1000, nginx from the unprivileged image, and Postgres as its own `postgres` user.
- In the cloud, `PUBLIC_DEMO=true` refuses every write to the demo families (403): uploads, fact review and undo, person confirm and merge, duplicate and photo/voice decisions. Members of a private family may make these writes on their own family, except uploads, which stay off unless `PUBLIC_DEMO_UPLOADS=true` (sign-up is open, so anyone could otherwise store photos of real people in the cloud). Sessions and Ask still work; scheduling and Ask store no free text, and a session's stop reason is kept only if it is one the app sends. On Cloud Run `data-processor` requires IAM; on GKE only the frontend is reachable from outside the cluster. Details in [`deployment.md`](deployment.md).
