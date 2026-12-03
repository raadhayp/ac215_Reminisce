# Screenshots

Every command runs from the repo root. Only synthetic families are shown (`fam-marsh`,
`fam-okafor`, `fam-russo`); real participants' photos and words are never in git.

## Milestone 4

Taken at commit `42e60e7` from a fresh clone's `make run` in mock mode (no API key; data version
`syn-00d53aea+gen-none+real-none`, shown in each footer), in Chromium with Playwright at
1440×900 (desktop) and 375×812 (phone, one screen). Desktop shots are full-page; phone shots
show the first screen with the bottom tab bar.

| File | Shows | How to reproduce |
|---|---|---|
| [`m4_upload_desktop.png`](m4_upload_desktop.png), [`m4_upload_phone.png`](m4_upload_phone.png) | Upload (Family role): photo, voice note, the uploader's own words, and the two consent questions (store and use: required; outside AI services: optional) | Family → Upload |
| [`m4_review_desktop.png`](m4_review_desktop.png), [`m4_review_phone.png`](m4_review_phone.png) | Review: the reviewer picker (the family's non-focal people), model suggestions marked *Unverified · AI guess* with Confirm / Not right / Not sure, and names to confirm | Family → Review on `fam-russo` |
| [`m4_memories_desktop.png`](m4_memories_desktop.png), [`m4_memories_phone.png`](m4_memories_phone.png), [`m4_memories_sheet_phone.png`](m4_memories_sheet_phone.png) | Memories: the family's photos as prints with people and fact badges; one memory opened in the bottom sheet (verified facts with who said them) | Family → Memories; tap a memory |
| [`m4_ask_desktop.png`](m4_ask_desktop.png), [`m4_ask_phone.png`](m4_ask_phone.png) | Ask: a grounded answer with "Memories used" citations, and a question with no matching memory ("no AI model was asked") | Family → Ask on `fam-russo`: "Where did Mom and Dad meet?", then "How do I fix a flat bicycle tire?" |
| [`m4_ask_citation_desktop.png`](m4_ask_citation_desktop.png) | A citation opened: the cited memory in the side sheet with its photo and verified facts | Ask, then click a citation |
| [`m4_search_desktop.png`](m4_search_desktop.png), [`m4_search_phone.png`](m4_search_phone.png) | Search: ranked results with cosine scores and the retrieved chunk text | Family → Search |
| [`m4_session_desktop.png`](m4_session_desktop.png), [`m4_session_phone.png`](m4_session_phone.png) | Session (Sessions role): the photo as a print, the open prompt and the hint ladder (hints from verified facts only), the outcome choices | Sessions → Session → Start, on `fam-marsh` |
| [`m4_progress_desktop.png`](m4_progress_desktop.png), [`m4_progress_phone.png`](m4_progress_phone.png) | Progress: summary figures, the recall-support chart over sessions (with a table equivalent), memory by memory, and a report card per practice session. Copy says "recall support", not a health measure | Sessions → Progress on `fam-okafor` after a few practice sessions (run sessions in the Session view; numbers differ from the shot) |
| [`m4_progress_history_phone.png`](m4_progress_history_phone.png) | One memory's practice history in the sheet, with its predicted chance of unaided recall | Progress → tap a memory |
| [`m4_schedule_desktop.png`](m4_schedule_desktop.png), [`m4_schedule_phone.png`](m4_schedule_phone.png) | Schedule: the suggested next date (at least 2 days after the last session) with the memories due and why, planned sessions (Start now / Mark done / Cancel), and the plan form | Sessions → Schedule on `fam-okafor` |
| [`m4_progress_dark_desktop.png`](m4_progress_dark_desktop.png), [`m4_ask_dark_desktop.png`](m4_ask_dark_desktop.png), [`m4_schedule_dark_phone.png`](m4_schedule_dark_phone.png) | The same views in the dark theme (`prefers-color-scheme: dark`) | Set the system (or browser devtools) to dark mode |

### CI, CD and the cloud

| File | Shows | How to reproduce |
|---|---|---|
| [`m4_ci_run.png`](m4_ci_run.png) | CI run `47227629717` on `4129f21`: all 16 jobs green, and the per-suite tests and coverage table the summary job writes to the run page | `gh run view <id>`; `gh run download <id> -D results && python scripts/ci_summary.py results` |
| [`m4_ci_playwright_report.png`](m4_ci_playwright_report.png) | The Playwright HTML report from CI (artifact `playwright-report`): 22 of 22 passed, 11 flows on desktop and phone | Download the `playwright-report` artifact and open `index.html` |
| [`m4_cd_run.png`](m4_cd_run.png) | CD run `47228316419` (started by the green CI run): build and push, migrations, deploy, smoke test; then the deployed recall-service's `/health` with the MLP | `gh run view <id> -v`; `curl -s <recall-service URL>/health` |
| [`m4_cloud_session_desktop.png`](m4_cloud_session_desktop.png), [`m4_cloud_ask_phone.png`](m4_cloud_ask_phone.png), [`m4_cloud_memories_desktop.png`](m4_cloud_memories_desktop.png) | The app on Cloud Run after CD: an adaptive session with the MLP's predicted chance, Ask, Memories | Open the frontend's Cloud Run URL |
| [`m4_cloud_monitoring.png`](m4_cloud_monitoring.png) | Charts drawn from the services' Cloud Monitoring data (requests and p95 latency per service, recall prediction latency, logged errors, including the first cloud ingest's error spike; see [`docs/deployment.md`](../deployment.md)) | Query the Cloud Monitoring API for the project; the live dashboard is in the console under Monitoring |

The W&B project is private, so the v2-vs-v3 comparison is committed as tables and figures in
[`docs/examples/experiments_v2_v3.md`](../examples/experiments_v2_v3.md) instead of a screenshot.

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
