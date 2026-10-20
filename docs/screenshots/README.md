# Screenshots

Taken from a local `make run` in mock mode, which replays recorded model outputs, so no API key is needed.

| File | Shows |
|---|---|
| `docker_compose_ps.png` | `docker compose ps -a` after `make run`: four services running, Postgres and the processor bound to `127.0.0.1`, and the data-collector exited with code 0 after finishing ingestion |
| `app_running.png` | Memory Graph tab for a synthetic family: memories with photos, people, fact badges (verified, unverified, family members disagree), and a person flagged for confirmation. The footer shows the data version and model versions |
| `app_search.png` | Search tab: the query "the day she became an American citizen", ranked results with cosine scores, and the exact retrieved chunk text for the top match |

Only synthetic families are shown. Real team photos are kept out of git.
