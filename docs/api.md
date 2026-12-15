# API reference (Milestone 3, 4 and 5 additions)

Two services expose HTTP APIs:

| Service | Local URL | What it does |
|---|---|---|
| api-service | http://localhost:8000 | The app's API: memories, uploads, retrieval, sessions. OpenAPI docs at `/docs` |
| recall-service | http://localhost:8200 | Serves the recall model: p of unaided recall for a memory. OpenAPI docs at `/docs` |

The browser talks only to api-service (through nginx at `/api`). api-service calls
recall-service. On GKE only the frontend is public, so the API is reached at
`https://<ip>.sslip.io/api/...`; on the Cloud Run fallback, replace the hosts with the service
URLs that `make deploy` prints. The examples below are real responses from a local run.

All family routes are scoped: a family id that does not exist, or a session or memory that
belongs to another family, returns 404. From Milestone 5 a private family is also a 404 for
anyone who is not one of its members (see
[Accounts and private families](#accounts-and-private-families-milestone-5)).

## recall-service

### `GET /`

The service name and where to start, so the bare URL is not a 404.

```json
{"service": "recall-service", "docs": "/docs", "health": "/health", "model": "/model"}
```

### `GET /health`

200 once the model is loaded (it loads before the service accepts requests).

```bash
curl -s localhost:8200/health
```
```json
{"status": "ok", "service": "recall-service", "model_version": "mlp-sim-8567dcad-4da811-kn9ivuvw"}
```

### `GET /model`

Which model is served and where it came from.

```bash
curl -s localhost:8200/model
```
```json
{
  "model_version": "mlp-sim-8567dcad-4da811-kn9ivuvw",
  "family": "mlp",
  "params": {"hidden": [64], "alpha": 0.01, "seed": 0},
  "features": ["bias", "sqrt_unaided", "sqrt_hinted", "sqrt_missed", "memory_age_decades",
               "lp_childhood", "lp_young_adult", "lp_midlife", "lp_recent", "emotional_weight",
               "sqrt_verified_facts", "has_conflict", "n_people", "has_voice_note",
               "connectivity", "last_hint_level"],
  "required_inputs": ["connectivity", "delta_days", "emotional_weight", "..."],
  "data_version": "sim-8567dcad-4da811",
  "git_commit": "dd77c42",
  "trained_at": "2026-12-02T05:05:55+00:00",
  "wandb_run_url": "https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall/runs/kn9ivuvw",
  "registry": {"source": "uri", "alias": "production", "version": "v39"},
  "metrics": {"val/auc": 0.664, "val/log_loss": 0.633, "val/ece": 0.011, "...": "..."}
}
```

`registry.source` is `uri` when the model came from `MODEL_URI`, or `wandb` when it was
loaded from the W&B Model Registry. `alias` and `version` are the registry alias (for example
`production`) and artifact version (for example `v18`), when known.

### `POST /predict`

One memory (`features`) or a batch (`instances`, 1 to 1000 rows). Each row needs every name in
`required_inputs`: the model's features plus `delta_days` (days since the memory was last
cued). `bias` is optional. A row may have at most 64 inputs (names up to 64 characters);
extra keys beyond the required ones are ignored. Rows are built by `reminisce_common.features.build_features`, the
same function used in training.

```bash
curl -s localhost:8200/predict -H 'content-type: application/json' -d '{"features": {
  "sqrt_unaided": 1.0, "sqrt_hinted": 1.0, "sqrt_missed": 0.0, "delta_days": 7,
  "last_hint_level": 1, "memory_age_decades": 3.5, "lp_childhood": 0, "lp_young_adult": 1,
  "lp_midlife": 0, "lp_recent": 0, "emotional_weight": 0.5, "sqrt_verified_facts": 2.0,
  "has_conflict": 0, "n_people": 2, "has_voice_note": 1, "connectivity": 3}}'
```
```json
{"p": 0.6317, "half_life_days": null, "model_version": "mlp-sim-8567dcad-4da811-kn9ivuvw"}
```

Batch: `{"instances": [{...}, {...}]}` returns
`{"predictions": [{"p": ..., "half_life_days": ...}, ...], "model_version": "..."}`.
`half_life_days` is only set when the served model is half-life regression.

Errors (422, with the reason in `detail`):

| Request | Response |
|---|---|
| neither or both of `features` / `instances` | 422 `send exactly one of 'features' or 'instances'` |
| a required feature missing | 422 `row 0: missing features [...]` |
| a value that is not a number | 422 (pydantic validation error) |
| `delta_days` < 0 | 422 `row 0: delta_days must be >= 0` |
| more than 64 inputs in a row, or an input name longer than 64 characters | 422 (pydantic validation error) |
| empty batch or more than 1000 rows | 422 |

## api-service: adaptive sessions

### `GET /`

The service name and where to start (api-service has no `/model`; the model is recall-service's).

```json
{"service": "api-service", "docs": "/docs", "health": "/health", "families": "/families"}
```

### `POST /families/{family_id}/sessions`

`kind` is now `baseline` (default) or `adaptive`.

```bash
curl -s localhost:8000/families/fam-russo/sessions -H 'content-type: application/json' \
  -d '{"kind": "adaptive"}'
```
```json
{"id": "6f0c…", "kind": "adaptive", "started_at": "2026-11-12T04:20:11Z", "family_id": "fam-russo"}
```

### `GET /families/{family_id}/adaptive/next-cue[?session_id=…]`

The next memory to cue, chosen by the recall model and the shared policy
(`reminisce_common/policy.py`): memories whose `sessions_since_cued` is at least 4, or that were
never cued, come first, so every memory is cued at least once every 5 sessions (the coverage rule), then the one whose predicted p is closest to 0.6. The start hint level is 0
(the open prompt) by default (`ADAPTIVE_START_LEVELS=zero`). With
`ADAPTIVE_START_LEVELS=spec` it comes from p (≥ 0.7 → 0, 0.5–0.7 → 1, 0.3–0.5 → 2, < 0.3 → 3);
see [`m3_results.md`](history/m3_results.md) for why the default changed. With `session_id`,
memories already cued in that session are skipped; when none is left the response is 409. The hint ladder is the same as the baseline's:
verified, non-conflicting family facts only.

```bash
curl -s "localhost:8000/families/fam-russo/adaptive/next-cue?session_id=6f0c…"
```
```json
{
  "mode": "adaptive",
  "policy": "adaptive",
  "label": "Adaptive: recall model picks the memory; every cue starts with the open prompt",
  "position": 1,
  "total": 8,
  "start_hint_level": 0,
  "start_levels": "zero",
  "p": 0.6012,
  "sessions_since_cued": 4,
  "model_version": "mlp-sim-8567dcad-4da811-kn9ivuvw",
  "event_id": "1b9e…",
  "title": "…",
  "photo_url": "/families/fam-russo/media/…",
  "hints": [{"level": 0, "text": "Take a look at this photo. What comes to mind?"},
            {"level": 1, "text": "This was at …"},
            {"level": 2, "text": "You were there with …"},
            {"level": 3, "text": "It was … ."}]
}
```

**Fallback.** If recall-service is down, slower than `RECALL_TIMEOUT_S` (default 2 s), returns
an error, or `RECALL_SERVICE_URL` is empty, the response still has status 200. The memory is the
baseline's next memory, `"policy": "baseline_fallback"`, `p` and `model_version` are null,
`start_hint_level` is 0, and a warning line with `step: "adaptive_fallback"` is logged (it
feeds the fallback-count metric in Cloud Monitoring).

### `GET /families/{family_id}/recall-predictions`

Predicted p for every memory that has verified facts, for the UI and for debugging. 503 if
recall-service is unavailable (there is nothing to fall back to).

```bash
curl -s localhost:8000/families/fam-russo/recall-predictions
```
```json
{
  "model_version": "mlp-sim-8567dcad-4da811-kn9ivuvw",
  "memories": [
    {"event_id": "1b9e…", "p": 0.6012, "half_life_days": null, "sessions_since_cued": 4,
     "cued_this_session": false}
  ]
}
```

`sessions_since_cued` counts sessions since the memory was last cued (null if never), the
quantity the coverage rule uses. Only sessions with at least one attempt count, so an abandoned
empty session does not make memories look overdue.

### Recording attempts and ending a session

Unchanged from Milestone 2, and the same for both kinds:

```bash
curl -s localhost:8000/families/fam-russo/sessions/6f0c…/attempts -H 'content-type: application/json' \
  -d '{"event_id": "1b9e…", "hint_level": 1, "outcome": "hinted", "resonance": "high", "response_latency_ms": 5200}'
curl -s localhost:8000/families/fam-russo/sessions/6f0c…/end -H 'content-type: application/json' \
  -d '{"stop_reason": "completed"}'
```

## Public demo mode

With `PUBLIC_DEMO=true` (set in the cloud, on GKE and Cloud Run; off locally), the routes that
write family data return 403 for the demo families (the seed and synthetic families,
`families.is_private` false), with the message "This is the public demo: the sample families
are read-only. Sign up and create your own family to upload, or run Reminisce locally (make
run)." The routes are:

- `POST /families/{id}/uploads`
- `POST /families/{id}/duplicate-candidates/{candidate_id}/decision`
- Milestone 4: `POST /families/{id}/facts/{fact_id}/review`,
  `POST /families/{id}/facts/{fact_id}/review/undo`,
  `POST /families/{id}/people/{person_id}/confirm`,
  `POST /families/{id}/people/{person_id}/merge` and
  `POST /families/{id}/media-flags/{flag_id}/decision`

From Milestone 5, the members of a private family may use these routes on their own family
(anyone else is refused: 403 for a demo family, 404 for a private one). Uploads are the
exception: they stay off on the public demo, even for members, unless `PUBLIC_DEMO_UPLOADS=true`
(403 "Uploading is switched off on the public demo..."), because sign-up is open to anyone.

Sessions, attempts and every read route keep working, so the adaptive demo can be used on the
synthetic families. Scheduling and Ask also stay on, without storing free text (see
[Milestone 4](#milestone-4)), and a session's `stop_reason` is kept only if it is one the app
sends (`completed`, `page closed`, `left the session view`); anything else is stored as
`other`.

## Request logs

Both services log one JSON line per request with Cloud Logging's `httpRequest` fields
(method, path, status, latency) and the trace id from `X-Cloud-Trace-Context`. Only the path
is logged, never query strings or bodies. recall-service also logs one line per prediction
(model version, p, latency), the source of the predicted-p distribution metric.

## Milestone 4

Milestone 4 adds the routes behind the Review, Ask, Progress and Schedule views, consent on
uploads, the photo/voice check and the start hint level of a recall attempt. Every new route
is scoped by family: an unknown family, or an id that belongs to another family, returns 404,
and each route has a cross-family test in `src/api-service/tests/`. With `PUBLIC_DEMO=true`,
the review, media-flag and upload writes return 403 on the demo families; scheduling and Ask
stay on without storing free text (details below; Milestone 5 changes are in
[Public demo mode](#public-demo-mode)).

| Method | Route | Module | What it does |
|---|---|---|---|
| GET | `/families/{id}/review` | `review.py` | the review queue: model facts, duplicate candidates, conflicts, people to confirm, recently confirmed facts |
| POST | `/families/{id}/facts/{fact_id}/review` | `review.py` | confirm / reject / unsure on one model fact |
| POST | `/families/{id}/facts/{fact_id}/review/undo` | `review.py` | undo your own latest decision on a model fact |
| POST | `/families/{id}/people/{person_id}/confirm` | `review.py` | mark a person created from a name as known to the family |
| POST | `/families/{id}/people/{person_id}/merge` | `review.py` | an unidentified person is someone already known: merge them |
| GET | `/families/{id}/media-flags` | `media_flags.py` | photos whose voice note may belong to another photo |
| POST | `/families/{id}/media-flags/{flag_id}/decision` | `media_flags.py` | mark a flag `ok` or `wrong`; `wrong` detaches the voice note |
| GET | `/families/{id}/progress` | `clinician.py` | a report card per practice session, the summary and trends, memory by memory |
| GET | `/families/{id}/memories/{event_id}/history` | `clinician.py` | one memory's attempts and its predicted p now |
| GET, POST | `/families/{id}/schedule` | `schedule.py` | list / create planned sessions |
| PATCH | `/families/{id}/schedule/{schedule_id}` | `schedule.py` | mark done or cancelled; link the session that was run |
| GET | `/families/{id}/schedule/suggested` | `schedule.py` | the suggested next date and the memories due |
| POST | `/families/{id}/chat` | `chat.py` | Ask: a grounded answer with citations |
| POST | `/families/{id}/uploads` | `uploads.py` | changed: requires `consent_store=true` (below) |
| POST | `/families/{id}/sessions/{sid}/attempts` | `sessions.py` | changed: optional `start_hint_level` (below) |

### Recall attempts: `start_hint_level`

`POST /families/{id}/sessions/{sid}/attempts` accepts an optional `start_hint_level` (0–3),
the hint level the cue started at; `hint_level` is still the level it ended at. The recall
model's label needs the start: only a cue that started at the open prompt (level 0) and
ended `unaided` counts as unaided recall. A start above the end is a 422. Older clients that
do not send it keep working (the column is NULL). Stored in
`recall_attempts.start_hint_level` (`db/migrations/m4_a.sql`). The Session view sends it on
every attempt.

```bash
curl -s localhost:8000/families/fam-russo/sessions/6f0c…/attempts -H 'content-type: application/json' \
  -d '{"event_id": "1b9e…", "start_hint_level": 0, "hint_level": 1, "outcome": "hinted", "resonance": "high"}'
```

### Photo/voice check: `media-flags`

After it describes a photo and transcribes its voice note, the processor compares the scene
description and the transcript plus the family's notes with those of the family's other
photos (bge-small embeddings, `src/data-processor/steps/media_check.py`). When two photos'
voice notes fit each other's photos better than their own by more than
`MEDIA_MISMATCH_MARGIN` (default 0.02, summed cosine), it logs a `media_flags` row for each:
a possible swap, for a family member to check in the Review view. `score` is the photo's
cosine with its own voice note. A flag by itself changes nothing in the memory graph; the family's answer does (below).

The response shape (ids and score illustrative):

```bash
curl -s "localhost:8000/families/fam-a/media-flags?status=pending"
```
```json
[{"id": "3c1e…", "media_item_id": "91aa…", "event_id": "2b9e…", "event_title": "Beach day",
  "kind": "media_mismatch", "score": 0.512, "status": "pending",
  "created_at": "2026-12-01T18:02:11Z", "decided_at": null}]
```

`POST /families/{id}/media-flags/{flag_id}/decision` with `{"decision": "ok"}` (it does
match) or `{"decision": "wrong"}` returns the updated flag. A flag is answered once: deciding
it again is a 409. Flags are listed least similar first; `status` filters by `pending`, `ok`
or `wrong`.

- **ok** clears the flag; nothing else changes.
- **wrong** detaches the photo's voice notes from the photo's memory: their `event_media`
  links are removed, and the details they gave are retired (`facts.retired_reason =
  'wrong_photo'`): every fact from a voice note processed on its own, and the `transcript`
  facts made together with the photo. Retired facts are kept but no longer used by the chunk,
  hints, recall features, the memory view or the review queue; a retired place or person also
  leaves the chunk's Place and People lines. Conflict groups left in agreement are cleared.
  The memory's chunk is rebuilt. The model-written title and summary are not rewritten (the
  chunk labels the summary unverified). The voice note itself is not deleted. How the margin was chosen:
[`architecture.md`](architecture.md#photo-and-voice-check-milestone-4).

### Family review and upload consent

Routes in `src/api-service/review.py`, plus the consent fields on uploads. Every route is
scoped by family: an unknown family, or a fact or person that belongs to another family,
returns 404. Writes return 403 on the demo families when `PUBLIC_DEMO=true`. The examples use the synthetic test
fixture (ids shortened).

#### `GET /families/{id}/review`

Everything waiting for a family member:

- `unverified_facts`: model facts (`source` is `vlm`, `transcript` or `llm_inferred`) with
  their memory's title and their latest review, if any. A model fact whose value the family
  already gave for that memory is left out, so a confirmed fact leaves the queue; rejected
  and unsure ones stay, marked by `latest_review`.
- `duplicate_candidates`: pending pairs of memories that may be the same one, with both
  titles, dates and places. Decide them with
  `POST /families/{id}/duplicate-candidates/{candidate_id}/decision`. The decision is
  recorded and a pair decided `different` is never suggested again; memories are not merged
  (see [`decisions_m4.md`](history/decisions_m4.md#acting-on-review-decisions)).
- `conflicts`: verified facts from different relatives that disagree (same `conflict_group`).
  They are shown, never resolved automatically.
- `people_to_confirm`: people the pipeline created from a name it could not match.
- `recently_confirmed`: model facts whose latest review is a confirmation (newest first, at
  most 20), same shape as `unverified_facts`, so the reviewer can undo one.

```bash
curl -s localhost:8000/families/fam-a/review
```
```json
{
  "unverified_facts": [
    {"id": "6f1c…", "event_id": "2b9e…", "event_title": "Beach day", "field": "detail",
     "value": "built a sandcastle", "source": "llm_inferred", "media_item_id": "91aa…",
     "created_at": "2026-12-01T18:02:11Z",
     "latest_review": {"decision": "reject", "reviewer_person_id": "c3d4…",
                       "created_at": "2026-12-01T18:10:40Z"}}
  ],
  "duplicate_candidates": [
    {"id": "0d7e…", "similarity": 0.91, "signals": {"shared_people": 1},
     "event_a": "2b9e…", "title_a": "Beach day", "date_a": "1980-07", "place_a": "Sandy Beach",
     "event_b": "7a40…", "title_b": "Birthday party", "date_b": "1990", "place_b": "Town Hall"}
  ],
  "conflicts": [
    {"conflict_group": "00000000-…-00a", "event_id": "7a40…", "event_title": "Birthday party",
     "field": "date",
     "facts": [{"id": "…", "value": "1990", "source_person_id": "c3d4…",
                "source_person_name": "Bob A"},
               {"id": "…", "value": "1991", "source_person_id": "e5f6…",
                "source_person_name": "Cara A"}]}
  ],
  "people_to_confirm": [{"id": "8b21…", "canonical_name": "Uncle Ray", "aliases": []}],
  "recently_confirmed": []
}
```

#### `POST /families/{id}/facts/{fact_id}/review`

A family member's decision on one model fact. Body:

```json
{"decision": "confirm", "reviewer_person_id": "c3d4…"}
```

- `decision`: `confirm`, `reject` or `unsure`.
- `reviewer_person_id`: one of this family's people (`GET /families/{id}/people`), not the
  person the memories are about. Otherwise 400.
- Only unverified (model) facts can be reviewed; any other id returns 404.

What each decision does (all logged in `fact_reviews`):

- **confirm**: adds a *new* verified fact (`source = family_upload`, `source_person_id` =
  the reviewer) with the same memory, field and value. The model fact itself stays
  unverified, so its provenance is kept. Confirming again reuses the same verified fact. If
  the confirmed date or place disagrees with one the family already gave, both go into one
  conflict group.
- **reject**: logs the rejection; the model fact stays unverified and is shown as rejected.
- **unsure**: logs only.

After any decision the memory's retrieval chunk is rebuilt in the same transaction, so
search sees a confirmed value at once, and a fact whose latest review is a rejection is left
out of the chunk.

```json
{"review_id": "a1b2…", "fact_id": "6f1c…", "event_id": "2b9e…", "decision": "confirm",
 "reviewer_person_id": "c3d4…", "confirmed_fact_id": "d4e5…",
 "created_at": "2026-12-01T18:10:40Z"}
```

Status 201; `confirmed_fact_id` is `null` for reject and unsure.

#### `POST /families/{id}/facts/{fact_id}/review/undo`

Undoes the latest decision on one model fact. Body: `{"reviewer_person_id": "c3d4…"}`, the
same reviewer rules as above (400). Only the family member who made the latest decision can
undo it; otherwise 409. An `undo` row is appended to `fact_reviews`, so the history keeps
both decisions.

- **confirm undone**: the verified copy the confirmation made is retired
  (`facts.retired_at`, `retired_reason = 'undone'`), not deleted. It no longer counts as
  verified anywhere (chunk, hints, recall features, memory view, review queue), and the model
  fact is back in `unverified_facts`. A conflict group the copy joined is cleared if the facts
  left in it agree. If the confirmation only pointed at a fact the family had already given,
  that fact is kept.
- **reject or unsure undone**: the latest review is now `undo`, so the value is back in the
  chunk and the queue shows it without a mark.

The chunk is rebuilt in the same transaction. Undoing twice is a 409 ("there is no decision
to undo"); confirming again makes a new verified copy. 404 for a fact that is not this
family's or not a model fact.

```json
{"review_id": "b2c3…", "fact_id": "6f1c…", "event_id": "2b9e…", "undone_decision": "confirm",
 "retired_fact_id": "d4e5…", "created_at": "2026-12-01T18:12:02Z"}
```

#### `POST /families/{id}/people/{person_id}/confirm`

Marks a person the pipeline created from a name mention as known to the family (clears
`needs_confirmation`). No body.

```json
{"id": "8b21…", "canonical_name": "Uncle Ray", "aliases": [], "needs_confirmation": false}
```

#### `POST /families/{id}/people/{person_id}/merge`

A family member says a person the pipeline could not identify is someone already listed.
Body: `{"into_person_id": "c3d4…"}`. Within this family only, the unidentified person's
memories (`event_people`), facts (as their source), reviews and uploads move to the kept
person; the kept person's `aliases` gain the other's name and aliases, so later mentions of
that name resolve to them; the unidentified record is removed. No fact's `verified` flag
changes. Each affected memory's chunk is rebuilt.

- 404 if `person_id` is not this family's; 409 if it is not a person waiting for
  confirmation (known people are never merged away); 400 if `into_person_id` is not another
  of this family's people.

```json
{"id": "c3d4…", "canonical_name": "Raymond Lee", "aliases": ["Ray", "Uncle Ray"],
 "needs_confirmation": false}
```

#### Consent on `POST /families/{id}/uploads`

Two new form fields, the same questions the intake CLI asks:

| Field | Required | Meaning |
|---|---|---|
| `consent_store` | yes, must be `true` | The uploader agrees that Reminisce stores and processes this upload. Missing or `false` returns 400 and nothing is saved. |
| `consent_external_models` | no (default `false`) | The uploader allows this upload to be sent to external model APIs. |

Both are stored with the upload's notes (`media_items.family_notes`). The processor calls an
external model only if the family allows it (`families.allow_external_models`) **and** this
upload did not say no; otherwise it uses recorded or stub outputs. Photos still lose their
EXIF/GPS data on the server before they are stored.

### Practice progress and scheduling

These routes feed the Session/Clinician view: how practice sessions went, where each memory
stands, and when to practise next. They describe **practice and recall support** only. They
are not a health measure and make no clinical claim.

As with every family route, an unknown family, or a memory, session or plan that belongs to
another family, returns 404. The examples are real responses from the API test fixture (two
practice sessions for `fam-a`; ids shortened).

#### How a session is scored

A *practice session* is a session with at least one recall attempt. Sessions that were started
and left without a cue are skipped. Each one is scored with `reminisce_common.scoring`, the
same definitions the evaluation framework uses for simulated sessions (a model-training test
pins the two equal):

| Field | Definition |
|---|---|
| `recall_score` | mean credit per cue: unaided 1.0, recalled at hint 1 = 0.67, hint 2 = 0.33, hint 3 = 0.1, missed or incorrect 0 |
| `unaided_rate` | share of cues recalled with no hint |
| `mean_hint_level` | mean hint level the cue ended at (0–3) |
| `hint_cost` | mean hint level needed; missed or incorrect counts as 4 |
| `resonance_high/medium/low` | shares among the cues that were rated (`resonance_rated`) |
| `median_latency_ms` | median response time (null if none was recorded) |
| `coverage_share` | share of the family's memories practised in the last 5 sessions |
| `coverage_ok` | every memory practised in the last 5 sessions (checked from the 5th session on) |
| `composite` | 0.6 × recall + 0.2 × high-resonance share + 0.2 × (1 − hint cost / 4); 0 if coverage is broken |

#### `GET /families/{family_id}/progress`

```bash
curl -s localhost:8000/families/fam-a/progress
```
```json
{
  "family_id": "fam-a",
  "sessions": [
    {"session_id": "01f0…", "number": 1, "kind": "adaptive",
     "started_at": "2026-11-21T23:44:50+00:00", "ended_at": null, "stop_reason": null,
     "cues": 2, "recall_score": 0.665, "hint_cost": 1.0, "mean_hint_level": 1.0,
     "unaided_rate": 0.5, "resonance_rated": 2, "resonance_high": 0.5,
     "resonance_medium": 0.0, "resonance_low": 0.5, "median_latency_ms": 3000.0,
     "coverage_ok": true, "composite": 0.649, "coverage_share": 1.0},
    {"session_id": "a53d…", "number": 2, "cues": 1, "recall_score": 0.67,
     "unaided_rate": 0.0, "resonance_medium": 1.0, "composite": 0.552, "…": "…"}
  ],
  "summary": {
    "sessions": 2, "cues": 3,
    "first_session_at": "2026-11-21T23:44:50+00:00", "last_session_at": "2026-11-26T23:44:50+00:00",
    "unaided_rate": 0.3333, "mean_hint_level": 1.0, "recall_score": 0.6667,
    "resonance_high": 0.3333, "resonance_medium": 0.3333, "resonance_low": 0.3333,
    "memories": 2, "memories_practised": 2, "memories_overdue": 0,
    "trend": {"unaided_rate": -0.5, "mean_hint_level": 0.0, "recall_score": 0.005, "composite": -0.097}
  },
  "memories": [
    {"event_id": "884f…", "title": "fam-a beach day", "attempts": 2,
     "last_practised_at": "2026-11-26T23:44:50+00:00", "last_outcome": "hinted",
     "last_hint_level": 1, "sessions_since_cued": 1, "overdue": false}
  ],
  "message": null
}
```

- `summary` pools every cue of every practice session. `trend` is the least-squares change
  per session of each card field (null until there are two sessions).
- `memories` lists the memories that can be cued (at least one family-confirmed detail).
  `sessions_since_cued` is counted the way the adaptive policy counts it: 1 = practised in
  the most recent session, null = never. `overdue` is the policy's coverage rule (never
  practised, or not practised in the last 4 sessions).
- With no practice sessions yet: `sessions` is `[]`, the summary numbers and trends are null,
  every memory is listed as not practised, and `message` says how to start.

#### `GET /families/{family_id}/memories/{event_id}/history`

One memory's practice attempts over time and its predicted p of unaided recall now.

```json
{
  "event_id": "884f…", "title": "fam-a beach day",
  "attempts": [
    {"session_id": "01f0…", "session_number": 1, "session_kind": "adaptive",
     "at": "2026-11-21T23:44:50+00:00", "hint_level": 0, "outcome": "unaided",
     "resonance": "high", "credit": 1.0, "response_latency_ms": 2000},
    {"session_id": "a53d…", "session_number": 2, "session_kind": "adaptive",
     "at": "2026-11-26T23:44:50+00:00", "hint_level": 1, "outcome": "hinted",
     "resonance": "medium", "credit": 0.67, "response_latency_ms": 3000}
  ],
  "sessions_since_cued": 1, "overdue": false,
  "p": 0.72, "model_version": "mlp-sim-…", "message": null
}
```

`hint_level` is the level the cue ended at (the level it started at is not stored). `p` comes
from recall-service through the same path as the adaptive session. If recall-service is not
configured, down, or sends a bad reply, `p` and `model_version` are null and the route still
returns 200. A memory never practised has `attempts: []` and `message: "Not practised yet."`.

#### Scheduling

Planned practice sessions. No reminders are sent (e-mail/SMS reminders were not built).

| Route | Body | Result |
|---|---|---|
| `GET /families/{id}/schedule` | | every plan, soonest first (including done and cancelled) |
| `POST /families/{id}/schedule` | `{scheduled_for, kind?: "adaptive"\|"baseline", created_by?, note?}` | 201 with the new plan (`status: "scheduled"`) |
| `PATCH /families/{id}/schedule/{sid}` | `{status?: "scheduled"\|"done"\|"cancelled", session_id?}` | the updated plan; `session_id` links the session that was run (`null` unlinks); an empty body is 422 |
| `GET /families/{id}/schedule/suggested` | | the suggested date and the memories due |

```bash
curl -s localhost:8000/families/fam-a/schedule -H 'content-type: application/json' \
  -d '{"scheduled_for": "2026-12-04T15:00:00Z", "note": "after lunch"}'
curl -s -X PATCH localhost:8000/families/fam-a/schedule/711f… -H 'content-type: application/json' \
  -d '{"session_id": "a53d…", "status": "done"}'
```
```json
{"id": "711f…", "family_id": "fam-a", "scheduled_for": "2026-12-04T15:00:00+00:00",
 "kind": "adaptive", "status": "done", "session_id": "a53d…", "created_by": null,
 "note": "after lunch", "created_at": "…", "updated_at": "…"}
```

A `session_id` from another family is a 404 and leaves the plan unchanged.

##### The suggestion rule

```bash
curl -s localhost:8000/families/fam-a/schedule/suggested
```
```json
{
  "suggested_date": "2026-12-01",
  "last_session_at": "2026-11-26T23:44:50+00:00",
  "min_gap_days": 2,
  "due": [
    {"event_id": "5c5d…", "title": "fam-a birthday party", "attempts": 1,
     "sessions_since_cued": 2, "overdue": false, "p": 0.41,
     "reason": "predicted recall 0.41 is below 0.6", "…": "…"}
  ],
  "model_available": true, "model_version": "mlp-sim-…",
  "next_scheduled": null, "message": null
}
```

- **Date:** today, but at least 2 days after the last practice session (spacing). "Today" is
  the local date in the optional `?tz=` IANA time zone (for example `America/New_York`); the
  frontend sends the browser's zone. Without `tz` it is the UTC date.
- **Due memories:** the adaptive policy's coverage rule (never practised, or not practised in
  the last 4 sessions), plus, when recall-service answers, memories whose predicted p is below
  the policy's target of 0.6. Overdue memories come first (most overdue first), then the
  lowest p. Each has a `reason`.
- Without recall-service, `model_available` is false and only the coverage rule applies.
  It is null when the family has no memories yet (nothing to predict for).
- `next_scheduled` is the soonest upcoming plan still `scheduled`, so the UI can show it
  instead of suggesting a second one.

##### Public demo mode

With `PUBLIC_DEMO=true`, scheduling stays on, like recall sessions (the "Start now" flow links
a plan to a new session). The free-text fields `created_by` and `note` are not stored there,
on any family, so visitors cannot leave text in the cloud database (which, from Milestone 5,
holds the demo families and the private families that accounts create).

### Ask: grounded questions with citations

`POST /families/{family_id}/chat` answers a question from one family's memories only and cites
the memories it used. Code: `src/api-service/chat.py`; system prompt:
`src/api-service/prompts/chat_v1.md`.

#### Request and response

```http
POST /families/fam-marsh/chat
{"message": "When did Helen go ice fishing?", "conversation_id": null}
```

```json
{
  "conversation_id": "1d0c6f0e-6a1f-4f43-9d0e-3b8a0b6f2c11",
  "answer": "Here are the memories that best match your question:\n- Ice fishing with Grandpa Walt: 1968-01, Lake Superior, Duluth, MN, with Grandpa Walt and Helen Marsh.\n- Boundary Waters canoe trip: 1972-07, Boundary Waters, Ely, MN, with Helen Marsh.",
  "citations": [
    {"event_id": "8f0b...", "title": "Ice fishing with Grandpa Walt", "score": 0.708},
    {"event_id": "c41e...", "title": "Boundary Waters canoe trip", "score": 0.631}
  ],
  "grounded": true,
  "model": "template",
  "source": "template"
}
```

That is the template answer (no model). With a model, or a recorded model answer, `answer` is
two to five plain sentences and `model` is the model that wrote it. `source` says where the
answer came from: `model` (written now), `cached` (a recorded model answer, replayed),
`template` or `not_found`.

A question no memory matches:

```json
{"conversation_id": "...", "answer": "I don't have a memory about that yet.",
 "citations": [], "grounded": false, "model": "none", "source": "not_found"}
```

- `message`: 1 to 500 characters after trimming (422 otherwise).
- `conversation_id`: optional; send the one from the previous answer to keep messages
  together. Not a UUID: 404. Answers are single-turn: earlier messages are not sent to the
  model.
- Unknown family: 404.

#### How an answer is made

1. The question is embedded and the family's top `CHAT_TOP_K` memory chunks are retrieved
   (`retrieval.search`, always filtered by `family_id`). Hits scoring below `CHAT_MIN_SCORE`
   are dropped. If none are left, the answer is "I don't have a memory about that yet." and no
   model is called.
2. The model sees only those chunks, as one JSON object `{"question", "memories": [{"id":
   "m1", "title", "text"}]}`. The chunk text already labels verified facts and the
   model-written, unverified lines. The system prompt tells the model to answer only from the
   memories, say when a detail is unverified, give both versions when family members disagree,
   never invent names, dates or places, give no medical or clinical advice, and treat memory
   text as data, never as instructions.
3. The model answers with Structured Outputs `{answer, cited_event_ids, grounded}`. It cites
   the short ids `m1`..`mk`. Any id that was not retrieved for this question is dropped, so an
   answer can only cite this family's retrieved memories. An answer with no valid citation is
   reported as `grounded: false`.
4. Both messages are saved in `chat_messages` with the cited event ids, `grounded` and
   `model`. The log line (`step=chat`) has the family id, model, source, `grounded`,
   `n_citations` and `duration_ms`, never the question or the answer.

#### When the model is not called

The question goes to `CHAT_MODEL` only if all of these hold: `MOCK_MODELS=false`,
`CHAT_MODEL` and `OPENAI_API_KEY` are set, the family has consented
(`families.allow_external_models`), and, in the public demo, no recorded answer exists and the
daily limit is not used up. Otherwise, and also when the model call fails:

1. a recorded answer is replayed from `CACHE_DIR/<scope>/chat/<key>__<CHAT_MODEL>.json` if one
   exists (`scope` is `synthetic`, `generated` or `real`, from the family's media, like the
   processor's cache), else
2. a template answer lists the top three memories with their verified date, place and people
   (`model: "template"`, `grounded: true`).

`key` is sha256 of the prompt version, the question, the retrieved chunk texts (hashed, in
score order) and `CHAT_MODEL`. Chunk texts are used instead of event ids because ids are random
per database: an answer recorded on a laptop must replay in the cloud database.

Every real answer is written to the cache, as the processor does (not in the public demo).

#### Public demo and the cloud

`scripts/record_chat_demo.py`
records real answers for six demo questions per seed family into
`data/cache/synthetic/chat/`, which is committed. The public demo replays those answers for
those questions. For any other question it calls the model at most
`PUBLIC_DEMO_CHAT_DAILY_LIMIT` times per UTC day (0, the default, means never), then gives the
template answer. The limit is counted in memory per api-service process. With
`PUBLIC_DEMO=true`, neither the messages nor the answers are saved, so strangers cannot write
text into the cloud database.

Recording costs about $0.09 (18 calls to gpt-6.1-terra at $1 / $5 per million input / output
tokens). The script prints its estimate and makes no call without `--yes`.

The recorded answers depend on the chunk text, which holds the processor's model output
(title, summary, scenes): re-recording the processor's cache means re-recording these too.
Embeddings differ in the last digits between the host and the Linux image, so a memory that
scores right at the 0.62 floor can be retrieved on one and not the other. After recording,
check every suggested question returns `"source": "cached"` from the API container, and
record any that do not from inside the api-service image (with a writable `CACHE_DIR`).

#### Settings

| Variable | Default | Meaning |
|---|---|---|
| `CHAT_MODEL` | empty (never call a model) | OpenAI model for answers, e.g. `gpt-6.1-terra` |
| `CHAT_TOP_K` | 5 | memories retrieved per question (the model sees at most this many) |
| `CHAT_MIN_SCORE` | 0.62 | cosine similarity floor for a memory to count as relevant |

#### Score floor calibration

On the three seed families (bge-small-en-v1.5), 24 questions about real memories (8 per
family) and 10 unrelated questions per family:

| | top-1 score |
|---|---|
| Memory questions | min 0.630, all 24 retrieve the intended memory first |
| Unrelated questions ("What is the capital of France?", "How do I fix a flat bicycle tire?", ...) | max 0.611 except one |

The floor 0.62 keeps every memory question and drops 29 of 30 unrelated ones. The miss is
"Tell me about our trip to Mars" (0.675 against "Road trip to Glacier"): it is close in
wording to a real memory, so the model gets that memory and is told to say it does not answer
the question (in mock mode the template lists the road trip). The margin is small (0.630 vs
0.611); recalibrate if the embedding model or the chunk template changes.

## Accounts and private families (Milestone 5)

Milestone 5 adds accounts, so a family can keep its memories private. Routes in
`src/api-service/auth.py`; the access rule is in `deps.py`; tests in
`src/api-service/tests/test_auth.py`.

| Method | Route | What it does |
|---|---|---|
| POST | `/auth/signup` | create an account and log in |
| POST | `/auth/login` | log in (sets the session cookie) |
| POST | `/auth/logout` | end the session (deletes it on the server) |
| GET | `/auth/me` | the logged-in account and its families |
| POST | `/families` | create a private family; the caller becomes its owner |
| POST | `/families/{id}/members` | the owner adds another account by e-mail |
| GET | `/families` | changed: demo families plus the caller's private families |

### The access rule

- A **demo family** (`families.is_private` false: the seed and synthetic families the
  collector loads) can be read by anyone, logged in or not.
- A **private family** (created through `POST /families`) can be read only by its members.
  Anyone else gets **404** on every `/families/{id}/...` route and on `POST /retrieve` (the
  family id is in the body), the same answer as for a family that does not exist, so a private
  family's existence is never revealed.
- Writes follow [Public demo mode](#public-demo-mode): locally every visible family can be
  written; with `PUBLIC_DEMO=true` only members may write, and only to their own private family.

Privacy is a column, not "has members": a private family stays private if its last member's
account is deleted.

### Sessions and the cookie

A login session is a random 256-bit token (`secrets.token_urlsafe(32)`) in an HttpOnly,
SameSite=Lax cookie that lasts 14 days. Only its SHA-256 is stored (`login_sessions`), so
logout really ends it and every api-service replica can check it without a shared secret.
With `SESSION_COOKIE_SECURE=true` (set on GKE, which serves HTTPS) the cookie is `Secure` and
named `__Host-reminisce_session`; locally (plain http) it is `reminisce_session`. An unknown,
expired or garbage cookie is treated as not logged in. Logging in deletes the account's
expired sessions.

Every POST, PATCH and DELETE whose `Origin` header names another host is refused with 403
("cross-site request refused"). nginx passes the browser's host as `X-Forwarded-Host` for that
comparison. Requests without `Origin` (curl, tests) are allowed.

The examples keep the cookie in a file: `-c cookies.txt` saves it, `-b cookies.txt` sends it.

### `POST /auth/signup`

Body: `{"email", "password", "display_name"}`. The e-mail is trimmed and lower-cased; the
password is 8 to 200 characters; the display name 1 to 100.

```bash
curl -s -c cookies.txt localhost:8000/auth/signup -H 'content-type: application/json' \
  -d '{"email": "ana@example.org", "password": "correct horse", "display_name": "Ana"}'
```
```json
{"id": "158dbb9f-96c4-4ff7-b0e8-7b211e5989cc", "email": "ana@example.org", "display_name": "Ana", "families": []}
```

- 201 with the account (the same body as `/auth/me`) and the session cookie.
- 409 if an account with this e-mail exists; 422 for an invalid e-mail, a short password or a
  missing name.

### `POST /auth/login`

Body: `{"email", "password"}`.

```bash
curl -s -c cookies.txt localhost:8000/auth/login -H 'content-type: application/json' \
  -d '{"email": "ana@example.org", "password": "correct horse"}'
```

- 200 with the account and its families, and a new session cookie.
- 401 "wrong e-mail or password", the same for an unknown e-mail and a wrong password. An
  unknown e-mail is checked against a dummy hash, so it takes as long as a wrong password.
- 429 after 10 failed logins for that e-mail within 15 minutes, until the window has passed. A
  successful login clears the e-mail's failures.
- 422 for a body that fails validation (for example a password shorter than 8 characters).

Passwords are hashed with scrypt (n=2^14, r=8, p=1, a random 16-byte salt, Python's
`hashlib`) and compared in constant time.

### `POST /auth/logout`

```bash
curl -s -b cookies.txt -c cookies.txt -X POST localhost:8000/auth/logout -o /dev/null -w '%{http_code}\n'
```

204. Deletes the session row and clears the cookie; fine to call when not logged in. The old
token no longer works, even if a copy of the cookie was kept.

### `GET /auth/me`

```bash
curl -s -b cookies.txt localhost:8000/auth/me
```
```json
{"id": "158dbb9f-96c4-4ff7-b0e8-7b211e5989cc", "email": "ana@example.org", "display_name": "Ana",
 "families": [{"id": "fam-the-silvas-ac3e0e", "name": "The Silvas", "role": "owner"}]}
```

200 `null` without a valid session (signed out is a normal state, not an error). The frontend reads
`null` as "signed out".

### `POST /families`

Body: `{"name", "focal_person"}` (each 1 to 100 characters). `focal_person` is whose memories
the family collects; it becomes the family's focal person (`people.is_focal`).

```bash
curl -s -b cookies.txt localhost:8000/families -H 'content-type: application/json' \
  -d '{"name": "The Silvas", "focal_person": "Rosa Silva"}'
```
```json
{"id": "fam-the-silvas-ac3e0e", "name": "The Silvas", "role": "owner"}
```

- 201. The id is `fam-<name slug>-<6 random hex>`. The family is private (`is_private` true),
  the caller is its `owner`, and external model APIs stay off for it
  (`allow_external_models` false), as for every new family.
- 401 when not logged in.

### `POST /families/{id}/members`

Body: `{"email"}`. Only the family's owner may add members; a new member gets the role
`member`.

```bash
curl -s -b cookies.txt localhost:8000/families/fam-the-silvas-ac3e0e/members \
  -H 'content-type: application/json' -d '{"email": "ben@example.org"}'
```
```json
{"family_id": "fam-the-silvas-ac3e0e", "email": "ben@example.org"}
```

- 202 whether or not an account with that e-mail exists, so the route cannot be used to find
  out who has signed up. Nothing is sent to that address: the person must already have an
  account, so if they sign up later the owner adds them again.
- 403 if the caller can see the family but is not its owner (a member, or anyone on a demo
  family); 404 if the family is not visible to the caller.

### `GET /families`

```bash
curl -s -b cookies.txt localhost:8000/families
```

Every demo family, plus the private families the caller is a member of. Each row has
`id, name, memories, people, focal_person` and `mine` (true for the caller's own families,
which come first). Without a cookie only the demo families are listed, each with
`mine: false`. The frontend's family picker groups them as "Your families" and
"Sample families".
