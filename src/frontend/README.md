# frontend

React 19 + Vite app, built into static files and served by nginx. nginx proxies `/api/*` to
the api-service (`API_UPSTREAM`), so the browser only ever calls its own origin and no backend
host is baked into the JavaScript.

| Tab | What it shows | API calls |
|---|---|---|
| Upload | Photo + notes + optional voice note (record or choose a file); live processing status | `POST /families/{id}/uploads`, `GET .../media/{id}/status` |
| Memory Graph | Event cards (photo, people, ✓ verified / ○ unverified / ! conflict badges), facts by provenance, voice features, people panel with aliases and "needs confirmation" | `GET /families/{id}/memories`, `GET /families/{id}/people` |
| Search | Query → top-k memories with cosine scores and the exact chunk text | `POST /retrieve` |
| Session | Baseline preview: fixed hint ladder from verified facts; observer records outcome + resonance | `GET .../baseline/next-cue`, `POST .../sessions`, `POST .../attempts` |

Every data view has loading, error and empty states (`src/components/States.jsx`). The footer
shows the data version, code version and model versions from `GET /runs/latest`.

Design: a family album — cream paper, photos as bordered prints, Newsreader for headings and
Atkinson Hyperlegible Next (designed for low-vision readers) for body text at an 18px base.
Fonts are bundled (Fontsource), so no third-party requests are made.

```bash
npm ci
npm run dev     # http://localhost:5173, proxies /api to localhost:8000 (API_PROXY_TARGET)
npm run lint
npm run build
```
