# Screenshots

Taken from a local `make run` in mock mode, which replays recorded model outputs, so no API key is needed.

| File | Shows |
|---|---|
| `docker_compose_ps.png` | `docker compose ps -a` after `make run`: four services running, Postgres and the processor bound to `127.0.0.1`, and the data-collector exited with code 0 after finishing ingestion |
| `app_running.png` | Memory Graph tab for a synthetic family: memories with photos, people, fact badges (verified, unverified, family members disagree), and a person flagged for confirmation. The footer shows the data version and model versions |
| `app_search.png` | Search tab: the query "the day she became an American citizen", ranked results with cosine scores, and the exact retrieved chunk text for the top match |

Only synthetic families are shown. Real team photos are kept out of git.

## Milestone 3 (to take by hand)

Save each file under this folder with the name given. Every command runs from the repo root.

| File | What to capture | How |
|---|---|---|
| `m3_wandb_run.png` | One W&B run page: config, data version, metrics, calibration plot, feature weights | Open the selected model's run: the URL is `wandb_run_url` in the output of `curl -s $(gcloud run services describe recall-service --region us-east1 --format 'value(status.url)')/model` |
| `m3_wandb_experiments.png` | The project's run table grouped by experiment (E1–E5 + sweeps) | https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall , group by "Group" |
| `m3_wandb_registry.png` | The model artifact with its `production` (or `candidate`) alias | In the run page: Artifacts → `recall-logistic` → Aliases |
| `m3_curl_cloud.png` | Terminal output of the smoke test: `/health`, `/model`, `/predict`, `/adaptive/next-cue` against Cloud Run | `make smoke-cloud` |
| `m3_cloud_run.png` | Cloud Run services list (4 services, all green) | `gcloud run services list --region us-east1` or Console → Cloud Run |
| `m3_vertex_job.png` | The finished Vertex AI custom training job | Console → Vertex AI → Training → Custom jobs |
| `m3_vertex_pipeline.png` | The pipeline graph: simulate → featurize → train → evaluate → register, all green | Console → Vertex AI → Pipelines |
| `m3_monitoring.png` | The "Reminisce (M3)" dashboard after a few requests | `make gcp-monitoring` prints the link; run `make smoke-cloud` twice first so charts have data |
| `m3_logs.png` | Logs Explorer with the prediction query from `docs/monitoring.md` | Console → Logging → Logs Explorer |
| `m3_adaptive_session.png` | The app's Session tab in adaptive mode, showing predicted p and the model version | Open the frontend URL from `make smoke-cloud`, pick a family, Session tab, choose "Adaptive" |
