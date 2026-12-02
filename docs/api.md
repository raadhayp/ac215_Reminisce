# API reference (Milestone 3 additions)

Two services expose HTTP APIs:

| Service | Local URL | What it does |
|---|---|---|
| api-service | http://localhost:8000 | The app's API: memories, uploads, retrieval, sessions. OpenAPI docs at `/docs` |
| recall-service | http://localhost:8200 | Serves the recall model: p of unaided recall for a memory. OpenAPI docs at `/docs` |

The browser talks only to api-service (through nginx at `/api`). api-service calls
recall-service. On Cloud Run, replace the hosts with the service URLs that `make deploy`
prints. The examples below are real responses from a local run.

All family routes are scoped: a family id that does not exist, or a session or memory that
belongs to another family, returns 404.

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
{"status": "ok", "service": "recall-service", "model_version": "logistic-sim-61252b2a-da44f9-2510ksjy"}
```

### `GET /model`

Which model is served and where it came from.

```bash
curl -s localhost:8200/model
```
```json
{
  "model_version": "logistic-sim-61252b2a-da44f9-2510ksjy",
  "family": "logistic",
  "params": {"C": 0.001, "seed": 0},
  "features": ["bias", "sqrt_unaided", "sqrt_hinted", "sqrt_missed", "memory_age_decades",
               "lp_childhood", "lp_young_adult", "lp_midlife", "lp_recent", "emotional_weight",
               "sqrt_verified_facts", "has_conflict", "n_people", "has_voice_note",
               "connectivity", "last_hint_level"],
  "required_inputs": ["connectivity", "delta_days", "emotional_weight", "..."],
  "data_version": "sim-61252b2a-da44f9",
  "git_commit": "ebc684d",
  "trained_at": "2026-11-12T03:51:55+00:00",
  "wandb_run_url": "https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall/runs/2510ksjy",
  "registry": {"source": "uri", "alias": null, "version": null},
  "metrics": {"test/auc": 0.633, "test/log_loss": 0.667, "test/ece": 0.041, "...": "..."}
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
{"p": 0.6317, "half_life_days": null, "model_version": "logistic-sim-61252b2a-da44f9-2510ksjy"}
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
see [`m3_results.md`](m3_results.md) for why the default changed. With `session_id`,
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
  "model_version": "logistic-sim-61252b2a-da44f9-2510ksjy",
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
  "model_version": "logistic-sim-61252b2a-da44f9-2510ksjy",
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

With `PUBLIC_DEMO=true` (set on Cloud Run, off locally), the routes that write family data
return 403 with a message saying the demo is read-only:

- `POST /families/{id}/uploads`
- `POST /families/{id}/duplicate-candidates/{candidate_id}/decision`

Sessions, attempts and every read route keep working, so the adaptive demo can be used on the
synthetic families.

## Request logs

Both services log one JSON line per request with Cloud Logging's `httpRequest` fields
(method, path, status, latency) and the trace id from `X-Cloud-Trace-Context`. Only the path
is logged, never query strings or bodies. recall-service also logs one line per prediction
(model version, p, latency), the source of the predicted-p distribution metric.
