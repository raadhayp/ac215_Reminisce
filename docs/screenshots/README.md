# Screenshots of the running system

Taken from a local `make run` in mock mode (no API key), replaying recorded model outputs.

| File | Shows |
|---|---|
| `app_graph.png` | Memory Graph tab: event cards with photos, people chips (dashed = needs confirmation), fact badges, the family panel |
| `app_conflict.png` | One memory expanded: two relatives' uploads linked to one event, the 1992 vs 1993 conflict kept side by side, verified vs unverified facts, the scene description, voice note transcript and voice features |
| `app_search.png` | Search tab: query → ranked memories with cosine scores |
| `app_session.png` | Session tab (baseline): fixed hint ladder from verified facts, outcome + resonance recording, footer with data and model versions |
| `app_upload_done.png` | Upload tab after a new upload was processed into a memory |
| `docker_compose_ps.txt` | `docker compose ps -a` after `make run`: four services healthy, the collector exited 0 |

## For the team (before submitting)

Add two screenshots from your own laptop:
1. A terminal showing `docker compose ps -a` after `make run` → `docker_compose_ps.png`
2. The browser at http://localhost:3000 → `app_running_<name>.png`
