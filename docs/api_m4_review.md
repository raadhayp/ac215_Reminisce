# API: family review and upload consent (Milestone 4)

Routes in `src/api-service/review.py`, plus the consent fields on uploads. Every route is
scoped by family: an unknown family, or a fact or person that belongs to another family,
returns 404. Writes return 403 when `PUBLIC_DEMO=true`. The examples use the synthetic test
fixture (ids shortened).

## `GET /families/{id}/review`

Everything waiting for a family member:

- `unverified_facts`: model facts (`source` is `vlm`, `transcript` or `llm_inferred`) with
  their memory's title and their latest review, if any. A model fact whose value the family
  already gave for that memory is left out, so a confirmed fact leaves the queue; rejected
  and unsure ones stay, marked by `latest_review`.
- `duplicate_candidates`: pending pairs of memories that may be the same one, with both
  titles, dates and places. Decide them with
  `POST /families/{id}/duplicate-candidates/{candidate_id}/decision`.
- `conflicts`: verified facts from different relatives that disagree (same `conflict_group`).
  They are shown, never resolved automatically.
- `people_to_confirm`: people the pipeline created from a name it could not match.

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
  "people_to_confirm": [{"id": "8b21…", "canonical_name": "Uncle Ray", "aliases": []}]
}
```

## `POST /families/{id}/facts/{fact_id}/review`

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

## `POST /families/{id}/people/{person_id}/confirm`

Marks a person the pipeline created from a name mention as known to the family (clears
`needs_confirmation`). No body.

```json
{"id": "8b21…", "canonical_name": "Uncle Ray", "aliases": [], "needs_confirmation": false}
```

## Consent on `POST /families/{id}/uploads`

Two new form fields, the same questions the intake CLI asks:

| Field | Required | Meaning |
|---|---|---|
| `consent_store` | yes, must be `true` | The uploader agrees that Reminisce stores and processes this upload. Missing or `false` returns 400 and nothing is saved. |
| `consent_external_models` | no (default `false`) | The uploader allows this upload to be sent to external model APIs. |

Both are stored with the upload's notes (`media_items.family_notes`). The processor calls an
external model only if the family allows it (`families.allow_external_models`) **and** this
upload did not say no; otherwise it uses recorded or stub outputs. Photos still lose their
EXIF/GPS data on the server before they are stored.
