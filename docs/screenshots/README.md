# Screenshots

Every command runs from the repo root. Only synthetic families are shown. Real team photos are kept out of git.

## Milestone 3

| File | Shows | How to reproduce |
|---|---|---|
| [`m3_wandb_run.png`](m3_wandb_run.png) | W&B run `45xet5bd` overview: the Vertex AI pipeline's training run (the model now in `production`), its command and hardware | Open https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall/runs/45xet5bd (the same URL is `wandb_run_url` in `curl -s https://recall-service-xrfclq4icq-ue.a.run.app/model`) |
| [`m3_wandb_experiments.png`](m3_wandb_experiments.png) | The W&B project run table: 77 runs grouped E1–E5, final, train | Open https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall and group runs by "Group" |
| [`m3_curl_cloud.png`](m3_curl_cloud.png) | Terminal output of the smoke test against Cloud Run: `/health`, `/model` with `production` v18, `/predict`, and the adaptive next-cue | `make smoke-cloud` |

## Milestone 2

Taken from a local `make run` in mock mode, which replays recorded model outputs, so no API key is needed.

| File | Shows | How to reproduce |
|---|---|---|
| [`docker_compose_ps.png`](docker_compose_ps.png) | `docker compose ps -a` after `make run`: four services running, Postgres and the processor bound to `127.0.0.1`, and the data-collector exited with code 0 after finishing ingestion | `make run`, then `docker compose ps -a` |
| [`app_running.png`](app_running.png) | Memory Graph tab for a synthetic family: memories with photos, people, fact badges (verified, unverified, family members disagree), and a person flagged for confirmation. The footer shows the data version and model versions | `make run`, open http://localhost:3000, pick a family |
| [`app_search.png`](app_search.png) | Search tab: the query "the day she became an American citizen", ranked results with cosine scores, and the exact retrieved chunk text for the top match | `make run`, open http://localhost:3000, Search tab, enter the query |
