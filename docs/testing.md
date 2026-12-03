# Testing

How Reminisce is tested, what each suite covers, the tools, how to run every suite on a
laptop, and what CI and CD run. Everything here runs in mock mode (`MOCK_MODELS=true`): no API
key, no paid call, the same on a laptop and in CI.

## Strategy

A test pyramid with three layers. Most tests sit at the bottom, where they are fast and point
at the broken line; fewer, slower tests at the top check that the pieces work together.

| Layer | What it checks | Runs against | Count (now) |
|---|---|---|---|
| **Unit** | One function or component: parsers, the hint ladder, the recall features, the policy, the API client's error mapping, React components | Nothing external: pure Python / jsdom, models mocked | most of the 421 Python tests, all 125 frontend tests |
| **Integration** | One service with its real dependencies: SQL against a real Postgres + pgvector, FastAPI routes through `TestClient`, the processor's full ingest of a seed family, a model trained and served | A throwaway Postgres (`REQUIRE_DB=1` makes these fail instead of skip) | the `integration`-marked Python tests |
| **System / end to end** | The whole product as a user meets it: the compose stack (Postgres, collector, processor, recall-service, API, nginx + React) driven over HTTP and through a real browser | `docker compose up` in mock mode | 6 HTTP system tests, 11 browser flows x 2 devices, plus the generated-dataset ingest |

Rules the suites keep:
- **Real Postgres, never a mock database.** Family scoping, pgvector search and the database's
  CHECK constraints are part of what is tested.
- **Family scoping is tested on every route.** Each family-scoped route has a test that another
  family's id gets a 404 (the API tests and `tests/system/`).
- **Provenance is tested.** Model output never becomes a verified fact (`data-processor`
  extraction and link tests, the hint-ladder tests).
- **Synthetic data only.** Fixtures are the three hand-built seed families; the end-to-end
  tests generate their own photo (random coloured squares) and a silent voice note at run time.
  No real participant data is ever used in a test.
- **Selectors a screen reader would use.** Browser tests find elements by role and label
  (`getByRole('tab', { name: /search/i })`, `getByLabel('Your name')`), never CSS classes, so a
  restyle does not break them and missing labels fail the test.

## Suites

| Suite | Where | Layer | Covers |
|---|---|---|---|
| common | `src/common/tests/` | unit + integration | config, the family-scoped DB helpers (refuse SQL without `family_id`), dates, embeddings, EXIF stripping, logging, the recall features and policy, schemas, storage, validation, compose/.env drift |
| data-collector | `src/data-collector/tests/` | unit + integration | loading seed/generated/real families, validation, registering media idempotently, the intake CLI, DVC version recording |
| data-processor | `src/data-processor/tests/` | unit + integration | transcription and vision stubs, extraction into unverified facts, person resolution, event linking and the match threshold, perceptual hashes, chunk text, a full ingest into Postgres |
| api-service | `src/api-service/tests/` | integration | every route through `TestClient` against Postgres: families, memories, uploads, retrieval, baseline and adaptive sessions (recall-service mocked, the fallback), duplicates, the hint ladder, public-demo mode, cross-family 404s; Milestone 4: review queue, media flags, progress and history, schedule, Ask (chat) |
| synthetic-generator | `src/synthetic-generator/tests/` | unit | planning, writing (mocked), the dataset checks |
| session-simulator | `src/session-simulator/tests/` | unit | the simulated forgetting rules and sessions |
| model-training | `src/model-training/tests/` | unit + integration | HLR and the model families, evaluation metrics, selection, policies, the pipeline steps |
| model-deploy | `src/model-deploy/tests/` | integration | recall-service `/`, `/health`, `/model`, `/predict` with a saved model |
| ml-workflow | `src/ml-workflow/tests/` | unit | the Vertex AI pipeline compiles, has its five steps in order, keeps secrets out of the spec; `run.py` builds and submits the Vertex job from the environment, reports run status and fails on a failed run (Vertex faked) |
| frontend unit | `src/frontend/src/**/*.test.js(x)` | unit | the API client (paths, JSON bodies, error messages incl. FastAPI validation errors, network failure), `useApi` (loading, data, error, reload), the shared loading/error/empty states, the components and media helpers, family labels, the App shell and role views, and each tab (Ask, Review, practice sessions, Memories, Search, Upload, Progress, Schedule) |
| browser end to end | `src/frontend/e2e/*.e2e.js` | system | pick `fam-russo` and see its memories; search shows the retrieved chunk text; a baseline session (start, reveal a hint, record the outcome, next cue, end); an adaptive cue shows the predicted chance or the fallback notice; upload a photo + voice note (with consent), processing reaches done, the memory appears; Review: confirming a suggested detail makes it verified in Memories; Ask: a suggested question gets a grounded answer and a citation opens the memory, and an unrelated question says no memory was found; Schedule: plan, cancel, Start now opens a running session; Progress: a recorded attempt shows in the latest session card. Each on desktop Chrome and a phone (Pixel 7), with an axe WCAG 2.1 A/AA check (including colour contrast) on each view, with reduced motion so axe sees settled colours |
| HTTP system | `tests/system/` | system | the same flows over HTTP against the running API, plus family scoping on memories, sessions, retrieval and media |
| generated ingest | `make e2e-generated` | system | generate a small dataset in mock mode, ingest it with the real containers, check the API serves it, and that model features from files and from the graph agree |

Why the browser tests live in `src/frontend/e2e/` and not a top-level `tests/e2e/`: they import
`@playwright/test` and `@axe-core/playwright`, which are pinned in the frontend's
`package-lock.json`. Node resolves imports from the test file's folder upward, so tests outside
`src/frontend/` could not find them without a second `package.json`. The Python system tests
have no such constraint and sit in `tests/system/`.

## Tools

| Tool | Used for |
|---|---|
| pytest, pytest-cov | every Python suite; line coverage (`coverage.xml`, Cobertura) and JUnit XML in CI |
| httpx / FastAPI `TestClient` | API integration tests and the HTTP system tests |
| Vitest, @vitest/coverage-v8 | frontend unit tests in jsdom, with V8 coverage |
| React Testing Library, user-event, jest-dom | rendering components and interacting the way a user does |
| Playwright | browser tests on desktop Chrome and a phone profile; traces and screenshots on failure |
| axe-core (`@axe-core/playwright`) | automated WCAG 2.1 A/AA accessibility check of each view |
| ruff | Python lint and format check |
| ESLint | frontend lint (React hooks rules) |
| actionlint, shellcheck | the workflow files and deploy scripts (run by hand) |

## Running the tests locally

| Command | What it runs | Needs |
|---|---|---|
| `make test` | pytest for all 9 Python services, models mocked | Docker (starts Postgres) |
| `make lint` | ruff check + format check, ESLint | `npm ci` in `src/frontend` for ESLint |
| `make test-frontend` | Vitest unit tests with a coverage table | Node 22 |
| `make test-e2e` | Playwright, desktop + phone, against `http://localhost:3000` | the app running (`make run`) |
| `make test-system` | `tests/system/` against `http://localhost:8000` | the app running (`make run`) |
| `make e2e-generated` | generate, ingest and check a small dataset | Docker |

One service, against a Postgres you already run, with your own database name (the tests drop
and recreate it; the name must end in `_test`):

```bash
REQUIRE_DB=1 POSTGRES_PORT=5433 POSTGRES_DB=reminisce_mine_test \
  uv run --directory src/api-service --frozen pytest
```

The browser tests by hand, against any running copy of the app:

```bash
cd src/frontend && npm ci && npx playwright install chromium
E2E_BASE_URL=http://localhost:3000 npx playwright test            # both devices
npx playwright test --project phone --headed                      # watch the phone run
npx playwright show-report e2e-results/report                     # the HTML report
```

`SYSTEM_BASE_URL` does the same for the HTTP system tests. Without it they are skipped, so a
plain pytest run never needs the stack.

## CI

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs on every push and pull request:

| Job | Steps |
|---|---|
| `lint` | ruff check and format check |
| `test` | one job per Python service against a throwaway Postgres + pgvector; `pytest --junitxml --cov-fail-under=50` fails the job below **50% line coverage** (the Milestone 4 rule); uploads `junit.xml` and `coverage.xml` |
| `pipeline` | compiles the Vertex AI pipeline and checks the committed `pipeline.yaml` matches |
| `frontend` | ESLint, Vitest with coverage (JUnit + Cobertura), production build |
| `docker` | builds every image |
| `generated-e2e` | the generated-dataset ingest above |
| `e2e` | starts the whole stack in mock mode with `docker compose up --wait`, runs Playwright (desktop + phone, axe on each view) and the HTTP system tests; uploads the HTML report, traces and screenshots as the `playwright-report` artifact |
| `summary` | collects every suite's JUnit and coverage files and writes one table to the run page: tests passed / failed / skipped and line coverage per suite, against the 50% gate and the **70% Milestone 5 target** |

Actions and images are pinned to commit SHAs and digests, so a re-tagged upstream release
cannot change what CI runs.

## CD

[`.github/workflows/cd.yml`](../.github/workflows/cd.yml) deploys to Cloud Run when CI passes
on a push to `milestone4` (`workflow_run`), or by hand (`workflow_dispatch`). It signs in to
Google Cloud with Workload Identity Federation (no key file), then runs
`deploy.sh build` (images tagged with the commit), `deploy.sh migrate` (the `db-init` job
applies `db/migrations/*.sql`), `deploy.sh services`, and `smoke.sh`, which calls the deployed
recall-service, api-service and frontend and fails the run on any error.

One-time setup: `make cicd-setup` creates the pool, the provider (accepting only the CD
workflow's tokens, see below), the `reminisce-deploy` service account with the four roles deploy needs,
and prints the repository variables (`--set-gh-vars` sets them). `make gcp-db` must have run
once since the Milestone 4 migration, so the `db-init` job applies migrations. The manual path
is the same steps from a laptop: `make deploy STEP=build`, `STEP=migrate`, `STEP=services`,
then `make smoke-cloud`.

### Who may deploy

The Workload Identity provider accepts a GitHub token only if **all** of these hold, so no
other workflow, branch or pull request can act as `reminisce-deploy`:

| Claim | Must be | Why |
|---|---|---|
| `repository_id`, `repository_owner_id` | this repository's and owner's numeric ids | ids survive a rename and cannot be claimed by someone who later takes the name |
| `ref` | in `CD_REFS` (default `refs/heads/milestone4`; add `refs/heads/main` for Milestone 5) | only the deploy branch |
| `workflow_ref` | starts with `<owner>/<repo>/.github/workflows/cd.yml@` | only the CD workflow, not `ci.yml` or a workflow added in a pull request |

CD is triggered by `workflow_run` and `workflow_dispatch`. GitHub runs both from the default
branch, and their token's `ref` is the default branch (`workflow_run`) or the dispatched branch
(`workflow_dispatch`), which is `refs/heads/milestone4` once `milestone4` is the default branch.
The service account's `workloadIdentityUser` binding is also limited to the principal set of
this repository's id. `cicd.sh` prints the exact condition before applying it.

## Coverage

Measured in CI on commit `4129f21` (2026-12-03, Milestone 4 final,
[run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/47227629717)) with the
commands above, models mocked, against Postgres 17 + pgvector. CI recomputes these on every
push and shows them on the run page.

| Suite | Tests | Line coverage | M4 gate (50%) | M5 target (70%) |
|---|---:|---:|---|---|
| api-service | 100 | 98% | pass | meets |
| common | 80 | 89% | pass | meets |
| data-collector | 57 | 92% | pass | meets |
| data-processor | 52 | 93% | pass | meets |
| synthetic-generator | 57 | 95% | pass | meets |
| session-simulator | 13 | 78% | pass | meets |
| model-training | 36 | 69% | pass | 1 pt short |
| model-deploy | 16 | 99% | pass | meets |
| ml-workflow | 10 | 99% | pass | meets |
| frontend (Vitest) | 125 | 97.0% | not gated | meets |
| browser end to end | 11 flows x 2 devices | n/a | passed locally against `make run` and in CI ([run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/46817388625)) | |
| HTTP system | 6 | n/a | all pass | |

`ml-workflow` reported no coverage before Milestone 4 because it had no `pytest-cov` and no
`--cov` option; it now measures coverage like the other services.

### Modules without tests (or below 60%), for Milestone 5

| Module | Coverage | Note |
|---|---:|---|
| `src/common/reminisce_common/http_logging.py` | 46% | request-logging middleware |
| `src/data-processor/batch.py` | 0% | the Cloud Run batch entry point (`PROCESSOR_MODE=batch`) |
| `src/session-simulator/simulator/to_db.py` | 0% | `make simulate-to-db` |
| `src/model-training/trainer/__main__.py` | 18% | CLI wiring |
| `src/model-training/trainer/experiments.py` | 51% | E1-E5 runner (run by `make experiments`, not by tests) |
| `src/model-training/trainer/report.py` | 15% | `docs/examples/experiments.md` writer |

Known gaps in the browser tests: they run against mock mode only (recorded model outputs), so
a real model's latency or failure is not exercised in a browser; the Vitest unit tests cover
the loading and error states instead.
