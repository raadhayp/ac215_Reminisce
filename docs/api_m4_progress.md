# API: practice progress and scheduling (Milestone 4)

These routes feed the Session/Clinician view: how practice sessions went, where each memory
stands, and when to practise next. They describe **practice and recall support** only. They
are not a health measure and make no clinical claim.

As with every family route, an unknown family, or a memory, session or plan that belongs to
another family, returns 404. The examples are real responses from the API test fixture (two
practice sessions for `fam-a`; ids shortened).

## How a session is scored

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

## `GET /families/{family_id}/progress`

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

## `GET /families/{family_id}/memories/{event_id}/history`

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
  "p": 0.72, "model_version": "logistic-sim-…", "message": null
}
```

`hint_level` is the level the cue ended at (the level it started at is not stored). `p` comes
from recall-service through the same path as the adaptive session. If recall-service is not
configured, down, or sends a bad reply, `p` and `model_version` are null and the route still
returns 200. A memory never practised has `attempts: []` and `message: "Not practised yet."`.

## Scheduling

Planned practice sessions. No reminders are sent (e-mail/SMS is planned for Milestone 5).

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

### The suggestion rule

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
  "model_available": true, "model_version": "logistic-sim-…",
  "next_scheduled": null, "message": null
}
```

- **Date:** today, but at least 2 days after the last practice session (spacing).
- **Due memories:** the adaptive policy's coverage rule (never practised, or not practised in
  the last 4 sessions), plus, when recall-service answers, memories whose predicted p is below
  the policy's target of 0.6. Overdue memories come first (most overdue first), then the
  lowest p. Each has a `reason`.
- Without recall-service, `model_available` is false and only the coverage rule applies.
- `next_scheduled` is the soonest upcoming plan still `scheduled`, so the UI can show it
  instead of suggesting a second one.

### Public demo mode

With `PUBLIC_DEMO=true`, scheduling stays on, like recall sessions (the "Start now" flow links
a plan to a new session, and the cloud holds synthetic families only). The free-text fields
`created_by` and `note` are not stored there, so visitors cannot leave text on the demo.
