# frontend

React 19 + Vite app, built into static files and served by nginx. nginx proxies `/api/*` to
the api-service (`API_UPSTREAM`), so the browser only ever calls its own origin and no backend
host is baked into the JavaScript.

A role switch picks the view: **Family** (Upload, Review, Memories, Ask, Search) or
**Sessions** (Session, Progress, Schedule). It is a view choice, not a permission: who may see
a family is decided by the API. The account menu in the header handles sign-in and private
families (below).

| Tab | What it shows | API calls |
|---|---|---|
| Upload | Photo + notes + optional voice note (record or choose a file); live processing status | `POST /families/{id}/uploads`, `GET .../media/{id}/status` |
| Memories | Memory cards (photo, people, verified / unverified / conflict badges); a card opens a sheet with facts by provenance and voice features; people panel with aliases and "needs confirmation" | `GET /families/{id}/memories`, `GET /families/{id}/people` |
| Review | The family review queue: model suggestions to confirm / reject / mark unsure (with undo), chosen reviewer from the family's people; names to confirm or merge; possible duplicates; photos whose voice note may belong to another photo | `GET .../review`, `POST .../facts/{id}/review[/undo]`, `POST .../people/{id}/confirm` or `/merge`, `POST .../duplicate-candidates/{id}/decision`, `GET .../media-flags`, `POST .../media-flags/{id}/decision` |
| Ask | A question about the family's memories; a grounded answer with "Memories used" citations that open the memory | `POST /families/{id}/chat`, `GET .../memories/{id}` |
| Search | Query → top-k memories with cosine scores and the exact chunk text | `POST /retrieve` |
| Session | Two modes. Baseline: fixed memory order. Adaptive: the recall model picks the next memory (selection only by default, so every cue still starts at the open prompt). Hints come from the fixed ladder of verified facts; the observer records outcome + resonance | `GET .../baseline/next-cue` or `GET .../adaptive/next-cue`, `POST .../sessions`, `POST .../attempts`, `POST .../end` |
| Progress | Practice summary, the recall-support chart over sessions (with a table), memory by memory, a report card per session; one memory's history in a sheet | `GET .../progress`, `GET .../memories/{id}/history` |
| Schedule | The suggested next date with the memories due and why; planned sessions (Start now / Mark done / Cancel); a form to plan one | `GET .../schedule/suggested?tz=`, `GET`/`POST .../schedule`, `PATCH .../schedule/{id}` |

The **account menu** (`src/components/AccountMenu.jsx`) sits in the header (icon only on
phones). Signed out, it opens a sheet to sign in or create an account. Signed in, it shows the
person's families and lets them create a private family, add a member by e-mail (owners only)
and sign out. The family picker groups families as "Your families" and "Sample families". The
session is an HttpOnly cookie the JavaScript never reads; `GET /auth/me` answering `null` means
signed out. Calls: `POST /auth/signup`, `POST /auth/login`, `POST /auth/logout`,
`GET /auth/me`, `POST /families`, `POST /families/{id}/members`.

Every data view has loading, error and empty states (`src/components/States.jsx`). The footer
shows the data version, code version and model versions from `GET /runs/latest`.

Design: see [docs/design_frontend.md](../../docs/design_frontend.md). In short, a family album:
quiet linen surfaces, one pine accent, and photos as bordered prints. It uses Newsreader for
headings and Atkinson Hyperlegible Next (designed for low-vision readers) at an 18px base,
with light and dark themes. Phones get a bottom tab bar; desktops get a side navigation.
Shared components live in `src/components/`. Fonts are bundled (Fontsource), so no
third-party requests are made. The app has a web manifest and icons, so it can be added to
a home screen.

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
npm test                # Vitest unit tests (jsdom, fetch mocked)
npm run test:coverage   # the same, with v8 coverage (fails below 80% of lines)
```

## Environment variables

| Variable | Use |
|---|---|
| `API_UPSTREAM` | nginx in the container: where `/api` is proxied (`http://api-service:8000` in compose) |
| `FRONTEND_PORT` | host port docker compose publishes (default 3000; nginx listens on 8080) |
| `API_PROXY_TARGET` | `npm run dev` only: where Vite proxies `/api` (default `http://localhost:8000`) |
