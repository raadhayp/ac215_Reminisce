# frontend

React 19 + Vite app, built into static files and served by nginx. nginx proxies `/api/*` to
the api-service (`API_UPSTREAM`), so the browser only ever calls its own origin and no backend
host is baked into the JavaScript.

| Tab | What it shows | API calls |
|---|---|---|
| Upload | Photo + notes + optional voice note (record or choose a file); live processing status | `POST /families/{id}/uploads`, `GET .../media/{id}/status` |
| Memory Graph | Event cards (photo, people, ✓ verified / ○ unverified / ! conflict badges), facts by provenance, voice features, people panel with aliases and "needs confirmation" | `GET /families/{id}/memories`, `GET /families/{id}/people` |
| Search | Query → top-k memories with cosine scores and the exact chunk text | `POST /retrieve` |
| Session | Two modes. Baseline: fixed memory order. Adaptive: the recall model picks the next memory (selection only by default, so every cue still starts at the open prompt). Hints come from the fixed ladder of verified facts; the observer records outcome + resonance | `GET .../baseline/next-cue` or `GET .../adaptive/next-cue`, `POST .../sessions`, `POST .../attempts`, `POST .../end` |

Every data view has loading, error and empty states (`src/components/States.jsx`). The footer
shows the data version, code version and model versions from `GET /runs/latest`.

Design: a family album — cream paper, photos as bordered prints, Newsreader for headings and
Atkinson Hyperlegible Next (designed for low-vision readers) for body text at an 18px base.
Fonts are bundled (Fontsource), so no third-party requests are made.

## Run alone

```bash
docker compose up frontend   # http://localhost:3000 (also starts the api-service it needs)
```

For development, from this folder:

```bash
npm ci
npm run dev     # http://localhost:5173, proxies /api to localhost:8000 (API_PROXY_TARGET)
npm run lint
npm run build
```

## Environment variables

| Variable | Use |
|---|---|
| `API_UPSTREAM` | nginx in the container: where `/api` is proxied (`http://api-service:8000` in compose) |
| `FRONTEND_PORT` | host port docker compose publishes (default 3000; nginx listens on 8080) |
| `API_PROXY_TARGET` | `npm run dev` only: where Vite proxies `/api` (default `http://localhost:8000`) |
