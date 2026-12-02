# Monitoring

Every Reminisce service and job writes one JSON object per log line to stdout. Cloud Run
sends stdout to **Cloud Logging**, which reads `severity` and `message` natively, so levels
and summaries show up as such in the Logs Explorer. Locally the same lines go to
`logs/<service>.jsonl`.

Set up with one command (safe to re-run): `make gcp-monitoring`. Config files are in
[`src/deployment/monitoring/`](../src/deployment/monitoring/).

## What each log line carries

| Field | Meaning |
|---|---|
| `severity`, `message` | Cloud Logging's level and summary (same values as `level`, `msg`) |
| `ts`, `service`, `run_id`, `item_id`, `step`, `duration_ms`, `model` | our own fields, unchanged since Milestone 2 |
| `httpRequest` | method, URL path, status, latency: one line per request from the middleware in api-service and recall-service |
| `logging.googleapis.com/trace` | trace id from the `X-Cloud-Trace-Context` header, so all lines of one request group together |
| `p`, `latency_ms`, `batch_size` | recall-service, one line per prediction (`step = "predict"`) |

No memory text, transcript, name or query string is ever logged. Request lines record the path
only.

## What is monitored and why

| Signal | Source | Why |
|---|---|---|
| Requests by status class, latency p95, instance count | Cloud Run built-in metrics | Is the app up, fast, and not scaling unexpectedly? |
| `reminisce_errors` | log-based counter: `severity >= ERROR`, by `service` | One number per service that should stay at zero |
| `recall_prediction_latency` | log-based distribution of `latency_ms` on prediction lines | The model must answer well inside the API's timeout, or the API falls back |
| `recall_predicted_p` | log-based distribution of `p` (10 buckets of 0.1), by model version | The start of drift monitoring: a shift in predicted p means the inputs or the population changed |
| `adaptive_fallback` | log-based counter of `step = "adaptive_fallback"` in api-service | How often an adaptive session silently became a baseline session |
| `chat_requests` (M4) | log-based counter of `step = "chat"` lines in api-service, labelled by `source` (`model`, `cached`, `template`, `not_found`) | How Ask is used, and how often it answers from a recorded answer or the template instead of a model |
| `chat_not_found` (M4) | log-based counter of chat lines with `grounded = false` | Questions Ask could not ground in a memory: a rising share means the score floor or retrieval needs a look |
| Alert: api-service 5xx | more than 5 server errors in 5 minutes | One alert only, to keep noise low |

The alert sends an e-mail to the team's gcloud account (`make gcp-monitoring` creates the
channel; set `ALERT_EMAIL` to use another address). Incidents also appear in the Cloud Console
under Monitoring → Alerting.

## How to open it

- **Dashboard "Reminisce (M3)"**: Cloud Console → Monitoring → Dashboards. `make gcp-monitoring`
  prints the direct link. Seven charts: API requests by status class, latency p95 per service,
  error lines per service, prediction latency p50/p95, predicted-p heatmap, fallbacks, instances.
  The two Ask metrics (M4) are created by the same `make gcp-monitoring` but have no dashboard
  chart yet: open them in Monitoring → Metrics Explorer (`logging/user/chat_requests`, grouped
  by `source`).
- **Alert policy**: Monitoring → Alerting → "Reminisce api-service 5xx responses".
- **Logs**: Logging → Logs Explorer, project `reminisce-512220`, with the queries below.

## Logs Explorer queries

All Reminisce lines from one service:

```
resource.type="cloud_run_revision"
resource.labels.service_name="api-service"
```

Errors from any service or job:

```
(resource.type="cloud_run_revision" OR resource.type="cloud_run_job")
severity>=ERROR
jsonPayload.service:*
```

Every prediction, with p and latency:

```
resource.type="cloud_run_revision"
resource.labels.service_name="recall-service"
jsonPayload.step="predict"
```

Adaptive fallbacks (recall-service down, slow or failing):

```
resource.type="cloud_run_revision"
resource.labels.service_name="api-service"
jsonPayload.step="adaptive_fallback"
```

Slow requests (over 1 s) on the API:

```
resource.type="cloud_run_revision"
resource.labels.service_name="api-service"
httpRequest.latency>"1s"
```

The ingestion jobs (collector, then processor batch):

```
resource.type="cloud_run_job"
resource.labels.job_name=("data-collector" OR "data-processor-batch")
```

From the terminal, the same filters work with `gcloud logging read`, for example:

```bash
gcloud logging read 'resource.labels.service_name="recall-service" AND jsonPayload.step="predict"' \
  --project reminisce-512220 --limit 5 --format json
```

## What we would add in Milestone 5

- **Data drift against training**: compare the live feature distributions (memory age, history
  counts, days since last cue) and the predicted-p distribution with the training set's, with
  a population stability index per feature, computed by a daily job. The p histogram above is
  the first piece.
- **Outcome monitoring**: once real sessions exist, the calibration of predictions against
  logged outcomes, by week. That is the signal for the performance-gated retraining job.
- **Uptime checks** on the frontend and API URLs.
