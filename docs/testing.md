# Testing

How Reminisce is tested, what each suite covers, the tools, how to run every suite on a
laptop, the pre-commit hooks, and what CI, CD and the retrain workflow run. Everything here runs
in mock mode (`MOCK_MODELS=true`): no API key, no paid call, the same on a laptop and in CI.

## Strategy

A test pyramid with three layers. Most tests sit at the bottom, where they are fast and point
at the broken line; fewer, slower tests at the top check that the pieces work together.

| Layer | What it checks | Runs against | Count (now) |
|---|---|---|---|
| **Unit** | One function or component: parsers, the hint ladder, the recall features, the policy, password hashing, the API client's error mapping, React components, the Pulumi program's resources | Nothing external: pure Python / jsdom / Pulumi mocks, models mocked | most of the 511 Python service tests, the 14 Pulumi tests, all 139 frontend tests |
| **Integration** | One service with its real dependencies: SQL against a real Postgres + pgvector, FastAPI routes through `TestClient` (accounts and sessions included), the processor's full ingest of a seed family, simulated sessions written to Postgres, a model trained and served | A throwaway Postgres (`REQUIRE_DB=1` makes these fail instead of skip) | the `integration`-marked Python tests and every test using the test database |
| **System / end to end** | The whole product as a user meets it: the compose stack (Postgres, collector, processor, recall-service, API, nginx + React) driven over HTTP and through a real browser | `docker compose up` in mock mode | 6 HTTP system tests, 12 browser flows x 2 devices (24 runs), plus the generated-dataset ingest |

Rules the suites keep:
- **Real Postgres, never a mock database.** Family scoping, private-family access, pgvector
  search and the database's CHECK constraints are part of what is tested.
- **Family scoping is tested on every route.** Each family-scoped route has a test that another
  family's id gets a 404 (the API tests and `tests/system/`). From Milestone 5 a test also
  checks that every `/families/{family_id}` route runs the access check, so a private family is
  a 404 to anyone who is not a member.
- **Provenance is tested.** Model output never becomes a verified fact (`data-processor`
  extraction and link tests, the hint-ladder tests).
- **Synthetic data only.** Fixtures are the three hand-built seed families and small fake
  families written by the tests; the end-to-end tests generate their own photo (random coloured
  squares) and a silent voice note at run time. No real participant data is ever used in a test.
- **Selectors a screen reader would use.** Browser tests find elements by role and label
  (`getByRole('tab', { name: /search/i })`, `getByLabel('Your name')`), never CSS classes, so a
  restyle does not break them and missing labels fail the test.

## Suites

| Suite | Where | Layer | Covers |
|---|---|---|---|
| common | `src/common/tests/` | unit + integration | config, the family-scoped DB helpers (refuse SQL without `family_id`), dates, embeddings, EXIF stripping and the image-size limit, logging, the recall features and policy, schemas, storage, validation, compose/.env drift |
| data-collector | `src/data-collector/tests/` | unit + integration | loading seed/generated/real families, validation, registering media idempotently, the intake CLI, DVC version recording, the follow-up scoring and loading |
| data-processor | `src/data-processor/tests/` | unit + integration | transcription and vision stubs, extraction into unverified facts, person resolution, event linking and the match threshold, perceptual hashes, the photo/voice mismatch check, chunk text, a full ingest into Postgres |
| api-service | `src/api-service/tests/` | integration | every route through `TestClient` against Postgres: families, memories, uploads, retrieval, baseline and adaptive sessions (recall-service mocked, the fallback), duplicates, the hint ladder, public-demo mode, cross-family 404s; Milestone 4: review queue, media flags, progress and history, schedule, Ask (chat); Milestone 5: sign-up, login and logout, server-side sessions (only the token hash stored, expiry, purge), private families and members, the `__Host-` secure cookie, cross-site writes refused, login throttling per e-mail, members writing to their own family on the public demo |
| synthetic-generator | `src/synthetic-generator/tests/` | unit | planning, writing (mocked), the dataset checks |
| session-simulator | `src/session-simulator/tests/` | unit + integration | the simulated forgetting rules and sessions, the CLI and input checks; `to-db` writes sessions into Postgres only for ingested families |
| model-training | `src/model-training/tests/` | unit + integration | HLR and the model families, evaluation metrics, selection, policies, the pipeline steps and the gate; Milestone 5: the CLI commands, the E1-E5 runners (training stubbed), the experiments report and the v2/v3 comparison, local and `gs://` file transfer (fake storage) |
| model-deploy | `src/model-deploy/tests/` | integration | recall-service `/`, `/health`, `/model`, `/predict` with a saved model |
| ml-workflow | `src/ml-workflow/tests/` | unit | the Vertex AI pipeline compiles, has its five steps in order, keeps secrets out of the spec; `run.py` builds and submits the Vertex job from the environment, reports run status, fails on a failed run, and `--wait` blocks and fails on a failed run (Vertex faked) |
| deployment (Pulumi) | `src/deployment/pulumi/tests/` | unit | the GKE program against Pulumi's mocks: settings defaults and overrides, a zonal cluster with Workload Identity and FUSE, the kubeconfig, four Deployments at the commit's tag, the Cloud SQL proxy and password only on database pods, read-only bucket mounts only on data pods, in-cluster service URLs, the Workload Identity binding, the migration Job named after the SQL, the HTTPS Ingress and certificate, unprivileged pods ([below](#the-pulumi-tests)) |
| frontend unit | `src/frontend/src/**/*.test.js(x)` | unit | the API client (paths, JSON bodies, error messages incl. FastAPI validation errors, network failure), `useApi` (loading, data, error, reload), the shared loading/error/empty states, the components and media helpers, family labels, the App shell and role views, each tab (Ask, Review, practice sessions, Memories, Search, Upload, Progress, Schedule), and the account menu (sign in, create an account, create a private family, add a member, sign out) against a small stateful fake backend |
| browser end to end | `src/frontend/e2e/*.e2e.js` | system | pick `fam-russo` and see its memories; the family picker has room for the whole family name; search shows the retrieved chunk text; a baseline session (start, reveal a hint, record the outcome, next cue, end); an adaptive cue shows the predicted chance or the fallback notice; upload a photo + voice note (with consent), processing reaches done, the memory appears; Review: confirming a suggested detail makes it verified in Memories; Ask: a suggested question gets a grounded answer and a citation opens the memory, and an unrelated question says no memory was found; Schedule: plan, cancel, Start now opens a running session; Progress: a recorded attempt shows in the latest session card. Each on desktop Chrome and a phone (Pixel 7), with an axe WCAG 2.1 A/AA check (including colour contrast) on each view, with reduced motion so axe sees settled colours |
| HTTP system | `tests/system/` | system | the same flows over HTTP against the running API, plus family scoping on memories, sessions, retrieval and media |
| generated ingest | `make e2e-generated` | system | generate a small dataset in mock mode, ingest it with the real containers, check the API serves it, and that model features from files and from the graph agree |

Why the browser tests live in `src/frontend/e2e/` and not a top-level `tests/e2e/`: they import
`@playwright/test` and `@axe-core/playwright`, which are pinned in the frontend's
`package-lock.json`. Node resolves imports from the test file's folder upward, so tests outside
`src/frontend/` could not find them without a second `package.json`. The Python system tests
have no such constraint and sit in `tests/system/`.

### The Pulumi tests

`src/deployment/pulumi/tests/test_stack.py` sets fixed stack config, replaces the Pulumi engine
with `pulumi.runtime.set_mocks`, then runs the real program modules (`settings`, `cluster`,
`workloads`). The mocks record every resource's inputs and answer the two lookups the program
makes (the database password from Secret Manager, the production model pointer in the bucket)
with fixed values, so the tests need no cloud account, no state and no network. Each test then
asserts on what was declared. Run them with:

```bash
cd src/deployment/pulumi && uv run --frozen pytest
```

They check the program's intent, not that GKE accepts it; `make k8s-preview` (a real
`pulumi preview`) and a deploy do that.

## Tools

| Tool | Used for |
|---|---|
| pytest, pytest-cov | every Python suite; line coverage (`coverage.xml`, Cobertura) and JUnit XML in CI |
| httpx / FastAPI `TestClient` | API integration tests and the HTTP system tests |
| Pulumi mocks (`pulumi.runtime.set_mocks`) | the GKE program's tests, without the cloud |
| Vitest, @vitest/coverage-v8 | frontend unit tests in jsdom, with V8 coverage (fails below 80% lines, `vitest.config.js`) |
| React Testing Library, user-event, jest-dom | rendering components and interacting the way a user does |
| Playwright | browser tests on desktop Chrome and a phone profile; traces and screenshots on failure |
| axe-core (`@axe-core/playwright`) | automated WCAG 2.1 A/AA accessibility check of each view |
| ruff | Python lint and format check |
| ESLint | frontend lint (React hooks rules) |
| pre-commit | runs ruff, ESLint, safety checks and the touched services' unit tests on `git commit` |
| actionlint, shellcheck | the workflow files and deploy scripts (run by hand) |

## Running the tests locally

| Command | What it runs | Needs |
|---|---|---|
| `make test` | pytest for the 9 Python services and the Pulumi program (`src/deployment/pulumi`), models mocked | Docker (starts Postgres) |
| `make lint` | ruff check + format check, ESLint, relative links in the docs | `npm ci` in `src/frontend` for ESLint |
| `make test-frontend` | Vitest unit tests with a coverage table | Node 22 |
| `make test-e2e` | Playwright, desktop + phone, against `http://localhost:3000` | the app running (`make run`) |
| `make test-system` | `tests/system/` against `http://localhost:8000` | the app running (`make run`) |
| `make e2e-generated` | generate, ingest and check a small dataset | Docker |
| `make hooks` | install the pre-commit hooks ([below](#pre-commit-hooks)) | uv |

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

## Pre-commit hooks

`make hooks` installs them once (`uvx pre-commit@4.7.0 install`); after that every
`git commit` runs the hooks on the staged files
([`.pre-commit-config.yaml`](../.pre-commit-config.yaml)). CI runs the same tools on every push,
so a commit made without the hooks is still checked there.

| Hook | Runs on | What it does |
|---|---|---|
| `ruff-check`, `ruff-format` (ruff v0.17.1) | Python files | lint, and a format check (`--check`: it reports, never rewrites) |
| `detect-private-key` | every file | refuses a committed private key |
| `check-added-large-files` | every file | refuses a file over 2 MB |
| `check-yaml`, `check-toml` | YAML, TOML | the file parses (multi-document YAML allowed) |
| `check-merge-conflict` | every file | no leftover merge markers |
| `eslint` | `src/frontend/**/*.js(x)` | the frontend lint (`npm ci` first if `node_modules` is missing) |
| `vitest` | `src/frontend/src/**/*.js(x)` | `vitest related --run` on the changed files: only the tests that import them |
| `unit-tests` | `src/**/*.py`, `.toml`, `.lock` | [`scripts/precommit_tests.sh`](../scripts/precommit_tests.sh): pytest for every Python service the commit touches (and the Pulumi program), fast on purpose: no coverage, stop at the first failure, database tests skip when no Postgres is running |

All hooks pass on the whole repository: [`examples/precommit.log`](examples/precommit.log) (2026-12-15).

Run every hook on every file, without committing:

```bash
uvx pre-commit@4.7.0 run --all-files
```

## CI

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs on every push and pull request:

| Job | Steps |
|---|---|
| `lint` | ruff check and format check |
| `test` | one job per Python service against a throwaway Postgres + pgvector; `pytest --junitxml --cov-fail-under=80` fails the job below **80% line coverage**; uploads `junit.xml` and `coverage.xml` |
| `deployment` | the Pulumi program's tests against mocks (no cloud call), with the same 80% gate; uploads its JUnit and coverage files |
| `pipeline` | compiles the Vertex AI pipeline and checks the committed `pipeline.yaml` matches |
| `frontend` | ESLint, Vitest with coverage (JUnit + Cobertura; fails below 80% lines), production build |
| `docker` | builds every image |
| `generated-e2e` | the generated-dataset ingest above |
| `e2e` | starts the whole stack in mock mode with `docker compose up --wait`, runs Playwright (desktop + phone, axe on each view) and the HTTP system tests; uploads the HTML report, traces and screenshots as the `playwright-report` artifact |
| `summary` | collects the JUnit and coverage files of `test`, `deployment`, `frontend` and `e2e` and writes one table to the run page: tests passed / failed / skipped and line coverage per suite, against the 80% gate ([`scripts/ci_summary.py`](../scripts/ci_summary.py); the Milestone 5 spec asks for 70%) |

The 80% gate (raised from 50% in Milestone 4) is our teaching fellow's standard, stricter than
the spec's 70%. Actions and images are pinned to commit SHAs and digests, so a re-tagged upstream
release cannot change what CI runs.

## CD

[`.github/workflows/cd.yml`](../.github/workflows/cd.yml) deploys to **GKE** after CI passes on
a push to `main` (`workflow_run` on a successful `ci` run whose event was a push, not a pull
request), or by hand from `main` (`workflow_dispatch`). It signs in to Google Cloud with Workload
Identity Federation (no key file), installs gcloud with `kubectl` and the GKE auth plugin, uv
and the Pulumi CLI 3.280.0, then:

1. **build**: `deploy.sh build` builds and pushes the images, tagged with the commit;
2. **deploy**: `k8s.sh up` runs `pulumi up` for the `prod` stack at that tag. Normally only the
   four Deployments' image tag changes (a rolling update, no downtime), plus a new migration Job
   when `db/` changed;
3. **smoke**: `k8s.sh smoke` calls the public URL (the page, API health, one family's next cue,
   review queue and media flags) and fails the run on any error;
4. **status**: `k8s.sh status` (nodes, pods, services, URL), even if a step failed.

The run page gets a summary with the tail of the deploy log, the cluster status and the smoke
output. One deploy runs at a time; a newer one waits instead of cancelling a rollout. The Cloud
Run deployment is not touched by CD ([`deployment.md`](deployment.md#cloud-run-deployment--fallback)).

[`.github/workflows/retrain.yml`](../.github/workflows/retrain.yml) runs the Vertex AI pipeline
on a push to `main` that changes the model's code (trainer, simulator, shared features and
scoring, `pipeline.py`) or a `data/**/*.dvc` pointer, or by hand. It trains on the simulator
inputs recorded in `latest.json` and waits for the run; only if the gate promoted the new model
(`production.json` changed) does it start `cd.yml` on `main`, which redeploys GKE with that
model ([`src/ml-workflow/README.md`](../src/ml-workflow/README.md#automated-retraining)).

CD has deployed GKE since 15 December 2026 ([first run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/49628608372)). `retrain.yml`
first ran the same day, started by hand ([run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/49636806414)); the gate kept the production model.

One-time setup: `make cicd-setup` creates the pool, the provider (accepting only the CD and
retrain workflows' tokens, see below), the `reminisce-deploy` service account with the roles
deploy and retraining need, and prints the repository variables (`--set-gh-vars` sets them);
then `make k8s-setup` grants it the GKE roles `pulumi up` needs
([`deployment.md`](deployment.md#identity-and-secrets)). The manual path is the same steps from a
laptop: `make deploy STEP=build`, `make k8s-up`, `make k8s-smoke`.

### Who may deploy

The Workload Identity provider accepts a GitHub token only if **all** of these hold, so no
other workflow, branch or pull request can act as `reminisce-deploy`:

| Claim | Must be | Why |
|---|---|---|
| `repository_id`, `repository_owner_id` | this repository's and owner's numeric ids | ids survive a rename and cannot be claimed by someone who later takes the name |
| `ref` | in `CD_REFS` (default `refs/heads/main`; it was `refs/heads/milestone4` in Milestone 4) | only the deploy branch |
| `workflow_ref` | starts with `<owner>/<repo>/.github/workflows/cd.yml@` or `<owner>/<repo>/.github/workflows/retrain.yml@` | only the CD and retrain workflows, not `ci.yml` or a workflow added in a pull request |

CD is triggered by `workflow_run` and `workflow_dispatch`, retrain by `push` and
`workflow_dispatch`. GitHub runs `workflow_run` and `workflow_dispatch` from the default branch;
their token's `ref` is the default branch (`workflow_run`) or the dispatched branch
(`workflow_dispatch`), and retrain's push trigger is limited to `main`, so all of them carry
`refs/heads/main`. The service account's
`workloadIdentityUser` binding is also limited to the principal set of this repository's id.
`cicd.sh` prints the exact condition before applying it.

## Coverage

Measured on `main` (2026-12-15, Milestone 5) on a laptop with the same commands CI
runs, models mocked, against Postgres 17 + pgvector. The test counts match the
[CI run on `main`](https://github.com/raadhayp/ac215_Reminisce/actions/runs/49633512078) of the same day.
CI recomputes these on every push and shows them on the run page.

| Suite | Tests | Line coverage | Gate (80%) | M4 (tests, coverage) |
|---|---:|---:|---|---|
| api-service | 127 | 98% | pass | 101, 98% |
| common | 91 | 89% | pass | 80, 89% |
| data-collector | 58 | 91% | pass | 57, 92% |
| data-processor | 53 | 93% | pass | 52, 93% |
| synthetic-generator | 57 | 95% | pass | 57, 95% |
| session-simulator | 24 | 98% | pass | 13, 78% |
| model-training | 72 | 92% | pass | 36, 69% |
| model-deploy | 16 | 99% | pass | 16, 99% |
| ml-workflow | 13 | 99% | pass | 10, 99% |
| deployment (Pulumi) | 14 | 90% | pass | new |
| frontend (Vitest) | 139 | 97.3% | pass | 125, 97.0% |
| browser end to end | 12 flows x 2 devices (24) | n/a | | 22 |
| HTTP system | 6 | n/a | | 6 |

Every Python suite and the frontend clear the 80% gate, and so the spec's 70%.

### Modules lacking tests

Coverage is measured per suite, on that package's own tests. Modules below 80% on that measure,
and the code with no tests at all:

| Module | Coverage | Why it is acceptable, or what would test it |
|---|---:|---|
| `src/data-processor/batch.py` | 0% | The Cloud Run Job entry point (`PROCESSOR_MODE=batch`): 18 lines that set up logging and call `run_batch`, which the ingest tests cover. Exercised by every Cloud Run ingest. A test calling `main()` against the test database with pending uploads would cover it |
| `src/deployment/pulumi/__main__.py` | 0% | Wiring only (settings, cluster, workloads, exports); every module it calls is tested against mocks. Importing it under the same mocks would cover it |
| `src/common/reminisce_common/http_logging.py` | 46% | The request-logging middleware (one `httpRequest` line per request). Not tested in `common`; it runs in api-service and recall-service and its lines are checked in Cloud Logging. A `TestClient` test asserting one line per request with path, status and latency would cover it |
| `src/data-collector/followup.py` | ~70% | The uncovered part transcribes the pilot's follow-up call recordings with faster-whisper on the team laptop, outside the repo; it cannot run in CI without real recordings. The scoring and loading modules around it are at 92-100% |
| `src/common/reminisce_common/chunks.py` | ~76% | `rebuild_chunk` (re-embed an event after a review) is tested through the data-processor and api-service review suites, not in `common`'s own |
| `src/common/reminisce_common/storage.py` | ~77% | The Cloud Storage backend (`STORAGE_BACKEND=gcs`, used on GKE for uploads); tests use the local backend. A fake GCS client, as model-training's tests use, would cover it |
| `src/common/reminisce_common/db.py` | ~79% | The connection pool and a few query helpers are not called by `common`'s own tests (the `family_id` guard is); every service's database tests use them |
| `src/synthetic-generator/generator/__main__.py` | ~75% | CLI branches for real-provider runs (provider credentials, the cost estimate); mock-mode generation is tested end to end |
| `src/synthetic-generator/generator/settings.py` | ~79% | The same real-provider settings branches |
| `src/synthetic-generator/generator/writers/__init__.py`, `anthropic_writer.py` | ~75%, ~71% | Choosing and calling a paid LLM provider; tests use the mocked writer so CI never needs a key. A test with a stubbed SDK client would cover the request building |
| `src/model-training/trainer/pipeline_steps.py` | ~79% | Reading the W&B key from Secret Manager and setting the W&B registry alias, which only run online on Vertex AI; the gate logic itself is tested |
| `scripts/*.py` (top level) | untested | Developer and analysis tools. The ones in the build (`check_links.py` in `make lint` and CI, `ci_summary.py` in CI, `retrieval_demo.py` in `make demo`, `check_generated_ingest.py` in `make e2e-generated`, `wait_for_batch.py` in `make warm-cache`) fail those runs if they break; the rest are one-off analysis and report scripts (threshold calibration, duplicate and mismatch reports, follow-up evaluation) |
| `src/deployment/scripts/*.sh` | untested | Shell, exercised by CD and by hand on every deploy; checked with shellcheck by hand. `k8s.sh smoke` and `smoke.sh` are themselves the deploy's tests |

Known gaps in the browser tests: they run against mock mode only (recorded model outputs), so
a real model's latency or failure is not exercised in a browser; the Vitest unit tests cover
the loading and error states instead. The browser tests also run only against the local compose
stack (plain HTTP), not against GKE; the deployed app is checked by `make k8s-smoke`.
