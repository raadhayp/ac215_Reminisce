# Reminisce: application design (Milestone 5)

This is the design document for the whole application as it stands at the end of
Milestone 5. It grows out of the Milestone 1 architecture slide
([`mockups/m1_architecture.png`](mockups/m1_architecture.png)) and gathers in one place what
was spread across the README, [`architecture.md`](architecture.md), [`api.md`](api.md) and
the milestone result pages. Deeper detail is linked, not repeated.

Contents:
[1. Problem and story](#1-problem-and-one-story) ·
[2. Users and flows](#2-users-and-primary-flows) ·
[3. Solution architecture](#3-solution-architecture) ·
[4. Technical architecture](#4-technical-architecture) ·
[5. Data flow](#5-data-flow-diagram) ·
[6. Sequence diagrams](#6-sequence-diagrams) ·
[7. API contract](#7-api-contract-summary) ·
[8. Why the data is hard to get](#8-why-the-data-is-hard-to-get) ·
[9. Synthetic data and matching](#9-how-the-data-was-synthesized-and-matched) ·
[10. Model selection](#10-model-selection) ·
[11. Evaluation](#11-evaluation) ·
[12. Privacy, consent and safety](#12-privacy-consent-and-safety) ·
[13. Code organization](#13-code-organization) ·
[14. Limits and future work](#14-limits-and-future-work)

---

## 1. Problem and one story

**Brain health across the cognitive spectrum.** Remembering shared life events, and
talking about them with family, is something everyone does and something that gets harder
with age and with cognitive decline. Reminiscence with personal photos is a common,
low-risk activity, but in practice it depends on one relative who knows the stories, and
nothing records which memories come back easily and which need help.

Reminisce is a **memory companion**:

1. Families upload photos and voice notes about shared memories. Reminisce turns them into a
   **family-verified memory graph**: who was there, where, when, what happened. What
   relatives said is kept strictly apart from what models guess.
2. A companion sits with the person and runs a **recall session**: a photo, an open prompt,
   then hints built only from verified family facts. A **learned recall model** picks which
   memory to show next.
3. The family and a caregiver or clinician see **how practice is going** (recall support over
   sessions, memory by memory), plan the next sessions, and can **ask questions** of the
   family's memories with answers that cite the memories they come from.

**Who it is for.** Healthy adults are our baseline and our first real data (the 10-person
pilot). Early cognitive decline, including young-onset Alzheimer's, is the motivation: the
same tool serves a family whose parent's recall is starting to need more hints. The
simulated people cover healthy, mild-decline and moderate-decline profiles so the recall
model is built for the whole spectrum.

**What it is not.** Reminisce is not a medical device. It makes no diagnosis, measures no
cognitive "score" and gives no clinical advice. Every number it shows is about practice and
recall support ("remembered on their own", "with hint 2"), and the UI footer says so.

---

## 2. Users and primary flows

| User | Device (typical) | Role in the app | What they do |
|---|---|---|---|
| **Family contributor** (often an adult child or grandchild) | phone | *Family*: Upload, Review, Memories, Ask, Search | share a photo with a few sentences and an optional voice note; confirm or reject what the models suggested; browse and ask about the memories |
| **Person + companion** in a session | tablet or laptop at a table | *Sessions*: Session | the companion shows a photo, reveals hints only if wanted, and records how it went |
| **Caregiver or clinician** reviewing practice | laptop | *Sessions*: Progress, Schedule | see recall support over sessions and per memory; plan the next session on a suggested date |

The role switch (Family / Sessions) is a choice of view, not a permission: both roles read
the same family's data. Who may see a family is decided by the API. The sample (demo)
families are open to anyone without signing in. From Milestone 5 a visitor can create an
account (the account menu in the header), create a **private family** and add relatives' accounts
as members; a private family is visible only to its members, and only they can review, plan and run
sessions on it. Owner and member are the only account roles; they
decide who may see and change a family, not which views are shown.

### Wireframes: from Milestone 1 to Milestone 4

| Milestone 1 mock-up | Milestone 2 app | Milestone 4 app |
|---|---|---|
| ![M1 mock-up: upload and verify, guided session, review](mockups/m1_app_mockup.png) | ![M2 Memory Graph tab](screenshots/app_running.png) | ![M4 Memories on a phone](screenshots/m4_memories_phone.png) |

The Milestone 1 mock-up had three screens: *Upload & Verify*, *Guided Recall Session* and
*Review & Update*. Milestone 2 built a desktop skeleton with four tabs (Upload, Memory Graph,
Search, Session). Milestone 4 rebuilt the frontend mobile-first and completed the three
screens of the original mock-up, plus Ask, Progress and Schedule (design system in
[`design_frontend.md`](design_frontend.md)). Every view, at phone and desktop size, is in
[`screenshots/`](screenshots/README.md).

### Flow 1: a family member shares and verifies a memory

| Step | Screen | API call | What happens behind it |
|---|---|---|---|
| 1 | **Upload** ([phone](screenshots/m4_upload_phone.png), [desktop](screenshots/m4_upload_desktop.png)): photo, voice note, the memory in their own words, date, place, people, two consent questions | `POST /families/{id}/uploads` | consent checked (400 without it); EXIF stripped; files stored by hash; processing starts |
| 2 | "Processing…" status | `GET /families/{id}/media/{mid}/status` (polled) | the processor transcribes, describes, extracts, links and embeds (sequence 6a) |
| 3 | **Review** ([desktop](screenshots/m4_review_desktop.png)): pick who is reviewing; Confirm / Not right / Not sure on each *Unverified · AI guess*; duplicate pairs; photo/voice checks; people to confirm | `GET /families/{id}/review`, `POST …/facts/{fid}/review`, `POST …/media-flags/{fid}/decision`, `POST …/people/{pid}/confirm` | a confirm adds a **new verified copy** credited to the reviewer; the memory's chunk is rebuilt so search and Ask see it at once |
| 4 | **Memories** ([desktop](screenshots/m4_memories_desktop.png), [sheet](screenshots/m4_memories_sheet_phone.png)) | `GET /families/{id}/memories` | verified (✓), unverified (○) and disagreeing (!) facts, each with who said it |
| 5 | **Ask** ([desktop](screenshots/m4_ask_desktop.png), [citation](screenshots/m4_ask_citation_desktop.png)): "Where did Mom and Dad meet?" | `POST /families/{id}/chat` | retrieval within the family, then a model, a recorded answer or a template; citations open the memory (sequence 6c) |

### Flow 2: a recall session

| Step | Screen | API call | What happens behind it |
|---|---|---|---|
| 1 | **Session** ([desktop](screenshots/m4_session_desktop.png)): choose adaptive or baseline, Start | `POST /families/{id}/sessions` | a session row |
| 2 | A photo as a print, the open prompt; hints revealed one at a time | `GET /families/{id}/adaptive/next-cue?session_id=…` | features → recall-service → p for every memory → the policy picks one (sequence 6b) |
| 3 | "What happened?": on their own / with hint *n* / not this time; how strongly it came back | `POST …/sessions/{sid}/attempts` | outcome, start and end hint level, resonance, latency; the outcome choices follow the hints shown |
| 4 | Next memory … End session (also sent when the view closes) | `POST …/sessions/{sid}/end` | the session ends; abandoned empty sessions do not count toward spacing |

### Flow 3: a caregiver or clinician reviews practice

| Step | Screen | API call | What it shows |
|---|---|---|---|
| 1 | **Progress** ([desktop](screenshots/m4_progress_desktop.png), [dark](screenshots/m4_progress_dark_desktop.png)) | `GET /families/{id}/progress` | recall support score, "on their own" share, mean hint level, a chart over sessions with a table equivalent, a report card per practice session |
| 2 | One memory's history ([phone](screenshots/m4_progress_history_phone.png)) | `GET …/memories/{eid}/history` | every attempt for that memory and the model's predicted chance of unaided recall now |
| 3 | **Schedule** ([desktop](screenshots/m4_schedule_desktop.png)): suggested date, memories due and why, planned sessions | `GET …/schedule/suggested`, `GET/POST/PATCH …/schedule` | spacing (at least 2 days after the last session), the coverage rule, then memories with predicted p below 0.6 |
| 4 | **Start now** on a plan | `POST …/sessions`, `PATCH …/schedule/{sid}` | opens the Session view with a new session linked to the plan |

---

## 3. Solution architecture

The same containers run locally under Docker Compose (`make run`) and on Google Cloud: from
Milestone 5 on a GKE cluster created by Pulumi, behind an HTTPS Ingress, with Cloud SQL, GCS
and Vertex AI (the Milestone 3-4 Cloud Run deployment is kept as a manual fallback). The
browser talks only to the API, through nginx.

![Reminisce system architecture: users and frontend, serving on GKE, external model API, managed data, data generation and ML training, CI/CD](figures/architecture.svg)

**How the pieces work together.** Every user reaches the cluster only through the HTTPS
Ingress; nginx serves the React app and proxies `/api` to api-service. An upload goes to
data-processor, which turns the photo and voice note into facts and one retrieval chunk in
Cloud SQL, storing every model output as an unverified guess until a family member confirms it
in the Review queue; Ask retrieves only this family's chunks with pgvector and lets
gpt-6.1-terra answer from them, with citations. Offline, the synthetic generator's
DVC-versioned datasets feed the Vertex AI pipeline, whose gate alone can promote a recall model
for recall-service, and GitHub Actions tests every push and deploys `main` to GKE with Pulumi.
(PNG for slides: [`figures/architecture.png`](figures/architecture.png).) The component view
below is the same system as text.

```mermaid
flowchart LR
    subgraph users["Users"]
        FAM["Family contributor<br/>phone"]
        COMP["Person + companion<br/>tablet or laptop"]
        CLIN["Caregiver or clinician<br/>laptop"]
    end
    FE["frontend<br/>React + nginx :3000"]
    API["api-service<br/>FastAPI :8000"]
    PROC["data-processor<br/>:8100"]
    COL["data-collector<br/>one-shot job"]
    RS["recall-service<br/>:8200"]
    PG[("PostgreSQL 17 + pgvector<br/>memory graph, sessions, reviews, chat")]
    MOD["Model adapters<br/>whisper-1 · gpt-6.1-terra · bge-small<br/>recorded replay in mock mode"]
    CHAT["Chat model<br/>gpt-6.1-terra or recorded or template"]
    subgraph offline["Offline: data and training"]
        GEN["synthetic-generator<br/>3 writer providers + personas"]
        SIM["session-simulator<br/>reads hidden ground truth"]
        TR["model-training<br/>E1-E5, selection, evaluation"]
        WB["W&B<br/>runs + registry"]
    end
    FAM & COMP & CLIN --> FE
    FE -->|"/api"| API
    COL -->|"register pending uploads"| PG
    API -->|"family-scoped SQL + vector search"| PG
    API -->|"POST /process/id"| PROC
    PROC --> MOD
    PROC -->|"events, facts, people, chunks, flags"| PG
    API -->|"features, then p"| RS
    API --> CHAT
    GEN --> COL
    GEN --> SIM --> TR --> WB
    TR -->|"selected model"| RS
```

| Component | Responsibility | Talks to |
|---|---|---|
| frontend | eight views in two roles; every data view has loading, error and empty states | api-service only (`/api` proxy) |
| api-service | the product's REST API: accounts and login, memories, uploads, review, retrieval, Ask, sessions, adaptive next-cue, progress, schedule; decides who may see and write each family | Postgres, data-processor, recall-service, the chat model |
| data-collector | validates seed, generated and real data, enforces consent, registers uploads, computes the data version | Postgres |
| data-processor | turns a photo + voice note into events, facts, people, links, conflicts, flags and one retrieval chunk | Postgres, model adapters |
| recall-service | serves the selected recall model: `POST /predict` returns p(unaided recall) | nothing (model files) |
| synthetic-generator, session-simulator, model-training, ml-workflow | offline: data, simulated sessions, experiments, the Vertex AI pipeline | files, W&B, GCS |

---

## 4. Technical architecture

### Technologies and why

| Layer | Technology | Why this one |
|---|---|---|
| Frontend | React 19 + Vite, plain CSS with design tokens, served by nginx | small and explainable; no UI framework (every line is ours); nginx serves static files and proxies `/api`, so the browser never needs the API's address |
| Fonts, icons | Newsreader + Atkinson Hyperlegible Next (bundled), one hand-drawn icon set | legibility for older readers; no third-party requests |
| API | FastAPI + pydantic, psycopg 3 with a pool, plain SQL | typed request/response models give OpenAPI for free; plain SQL with no ORM keeps family scoping visible in every query |
| Database | PostgreSQL 17 + pgvector | one store for the graph, sessions and vectors; family filter and vector search in one query; CHECK constraints enforce provenance |
| Embeddings | `BAAI/bge-small-en-v1.5` via fastembed (ONNX, CPU) | strong small retrieval model; no GPU, no network, no cost |
| Perception models | OpenAI whisper-1 (word timestamps), gpt-6.1-terra (scene, extraction) with Structured Outputs | cheap, reliable JSON with a claimed source per field |
| Chat model | `gpt-6.1-terra` (`CHAT_MODEL`), Structured Outputs | a current model that outlives the Dec 11 shutdown of gpt-5-mini |
| Synthetic writers | OpenAI `gpt-6-luna`, Anthropic `claude-haiku-5-5`, Google `gemini-3.8-flash` on Vertex AI | three providers so the text is not one model's voice |
| Recall model | scikit-learn: logistic regression served (M3); an MLP selected on the 10× data and served (M4); LightGBM and HLR compared | selected by a pre-registered rule; calibrated |
| Experiments | Weights & Biases (runs, artifacts, registry aliases) | every run records config, data version, commit and the model |
| Accounts | server-side sessions in Postgres, scrypt from Python's `hashlib` | no JWT library or new dependency; logout really ends a session; any replica can check it ([`decisions_m5.md`](decisions_m5.md)) |
| Packaging | one Dockerfile + `pyproject.toml` + `uv.lock` per Python service; `package-lock.json` for the frontend | pinned, reproducible builds; the same images locally, on GKE and on Cloud Run |
| Kubernetes (M5) | GKE Standard, one zonal cluster, a node pool autoscaling 1-3 `e2-standard-2` nodes; Cloud SQL Auth Proxy as a native sidecar; Cloud Storage FUSE for runtime data | a node-scaling demo we control; the free tier covers one zonal cluster's management fee |
| Infrastructure as code (M5) | Pulumi in Python (`src/deployment/pulumi`), state in GCS, passphrase in Secret Manager | the cluster and every Kubernetes object in one program, in the language the rest of the code uses, testable with mocks |
| Public entry (M5) | GKE Ingress (external Application Load Balancer), a global static IP, a Google-managed certificate on `<ip>.sslip.io`, HTTP to HTTPS redirect | HTTPS without owning a domain; needed for the Secure session cookie and for the microphone |
| Identity (M5) | Workload Identity: pods act as `reminisce-run`; nodes as `reminisce-gke-node` | no key files in the cluster; the same Google identity as Cloud Run |
| Cloud | Cloud SQL, GCS, Secret Manager, Artifact Registry, Vertex AI, Cloud Logging/Monitoring (used by both deployments); Cloud Run services + jobs (M3-M4, now a manual fallback, `make deploy`) | managed services, no database or registry to run ourselves; Cloud Run scales to zero |
| CI/CD | GitHub Actions; Workload Identity Federation for deploys; CD from `main` runs `pulumi up` | no key files; pinned action SHAs |
| Retraining (M5) | `retrain.yml` runs the Vertex AI pipeline when model code or data changes on `main`; redeploys through `cd.yml` only after the gate promotes | a rejected model never reaches users; one deploy path |
| Quality gates (M5) | pre-commit hooks (ruff, ESLint, Vitest related tests, the touched services' unit tests, safety checks); 80% line coverage per Python suite, the Pulumi tests and the frontend, enforced in CI | problems are caught before a commit and again in CI |
| Tests | pytest, Vitest + Testing Library, Playwright + axe | unit to browser, all in mock mode ([`testing.md`](testing.md)) |

### Patterns

- **Pure pipeline steps.** Each processor step (`transcribe`, `describe`, `extract`,
  `resolve`, `link`, `photo_hash`, `media_check`, `chunk`) is a function from inputs to
  records in `src/data-processor/steps/`; the orchestrator owns the transaction and the
  per-family lock. Steps are tested alone and can become pipeline components.
- **Provenance layer.** Model outputs are stored as unverified facts with their source
  (`transcript`, `vlm`, `llm_inferred`); a CHECK constraint makes `verified = true`
  impossible unless `source = 'family_upload'`. Code, not the model, decides provenance.
  Review adds a verified *copy* credited to a family member; the model fact is never flipped.
- **Mock / replay.** Every model call goes through one adapter (`models.py`) that, with
  `MOCK_MODELS=true`, replays recorded real responses (keyed by a content hash) or a
  deterministic stub. The whole system, CI and the cloud demo run with no API key. Ask
  uses the same idea: answers recorded once with the real model replay in the cloud.
- **Fallback.** Anything optional degrades instead of failing: the adaptive next-cue falls
  back to the baseline order if recall-service is down, slow (2 s) or malformed; Ask falls
  back to a recorded answer, then a template; the processor leaves an item `pending` for
  the next batch if it cannot be reached.
- **Shared feature and scoring code.** `reminisce_common.features` builds the recall
  model's inputs in training and serving; `reminisce_common.scoring` scores simulated
  sessions in evaluation and real sessions in the Progress view; `reminisce_common.chunks`
  builds the retrieval chunk in the processor and in the API (after a review). One
  definition each, with parity tests.
- **Family scoping by construction.** `reminisce_common.db` refuses family-scoped SQL without
  a `family_id` parameter; every route resolves the family first (`require_family` in
  `deps.py`) and returns 404 for another family's ids, and, from M5, for a private family the
  caller is not a member of.
- **Configuration from the environment.** Hosts, ports, models, thresholds and buckets come
  from env vars (`.env.example` documents every one), so the same images run locally, on
  GKE and on Cloud Run.
- **Idempotent schema migrations.** `db/init.sql` plus `db/migrations/*.sql`
  (`CREATE … IF NOT EXISTS`), applied by compose, by the test reset, by the Cloud Run
  `db-init` job and on GKE by a migration Job named after the SQL files' hash, so it runs
  once per change.

---

## 5. Data-flow diagram

```mermaid
flowchart LR
    subgraph ingest["1. Ingestion"]
        UP["App upload<br/>photo, voice, notes, consent"]
        SEED["Seed + generated families<br/>family.json"]
        REAL["Real pilot<br/>intake CLI, DVC"]
        FU["Follow-up calls<br/>followup.py, local only"]
    end
    subgraph pre["2. Preprocessing"]
        VAL["Validate schema and consistency<br/>consent gate, EXIF strip, hash"]
        REG["media_items pending<br/>FamilyNotes, data version"]
    end
    subgraph infer["3. Models and inference"]
        TX["Transcribe<br/>whisper-1"]
        DS["Describe scene<br/>gpt-6.1-terra"]
        EX["Extract event<br/>gpt-6.1-terra"]
        POST["Provenance, resolve people,<br/>link events, conflicts, media check"]
        EMB["Chunk + embed<br/>bge-small"]
        RM["Recall model<br/>recall-service"]
        LLM["Chat model or replay"]
    end
    DB[("Postgres + pgvector<br/>events, facts, people, chunks,<br/>sessions, attempts, reviews, plans, chat")]
    subgraph apiL["4. API"]
        R1["memories, review, search"]
        R2["next-cue, progress, schedule"]
        R3["chat with citations"]
    end
    UI["5. Frontend<br/>8 views"]
    UP & SEED & REAL --> VAL --> REG --> DB
    FU -->|"scored rows"| DB
    DB --> TX & DS
    TX & DS --> EX --> POST --> EMB --> DB
    DB --> R1 --> UI
    DB --> R2
    R2 <--> RM
    R2 --> UI
    DB --> R3
    R3 <--> LLM
    R3 --> UI
    UI -->|"attempts, decisions, plans"| DB
```

Data versions: every event, fact and chunk carries a `pipeline_run_id`, so each memory traces
back to the data version (`syn-…+gen-…+real-…`), the git commit and the model IDs, shown in
the UI footer ([`data_versioning.md`](data_versioning.md)).

---

## 6. Sequence diagrams

### 6a. Upload → processor → graph

```mermaid
sequenceDiagram
    autonumber
    actor U as Family member
    participant FE as Frontend
    participant API as api-service
    participant ST as Storage
    participant DB as Postgres
    participant P as data-processor
    participant M as Models or replay
    U->>FE: photo, voice note, notes, consent
    FE->>API: POST /families/{id}/uploads
    API->>API: consent_store true? else 400
    API->>API: re-encode photo from pixels, EXIF dropped
    API->>ST: save by sha256
    API->>DB: media_items pending, family_notes, commit
    API->>P: POST /process/{photo_id}, ID token on Cloud Run
    API-->>FE: 202 processing
    P->>DB: lease the item, per-family advisory lock
    P->>M: transcribe, describe scene
    P->>M: extract event with a claimed source per field
    P->>P: provenance in code, resolve people
    P->>DB: link at 0.94 + shared person + date rule, or new event
    P->>DB: conflicts flagged, suspected photo/voice swaps flagged
    P->>DB: rebuild chunk, embed, upsert, status done
    loop every 1.5 s
        FE->>API: GET /media/{id}/status
        API-->>FE: processing or done
    end
    FE-->>U: Memory added
```

If the processor is unreachable the item stays `pending` and the next batch processes it.
A voice note added later to an already-processed photo is processed on its own and folded
into the photo's memory.

### 6b. Adaptive session cue → recall-service → fallback

```mermaid
sequenceDiagram
    autonumber
    actor C as Companion
    participant FE as Session view
    participant API as api-service
    participant DB as Postgres
    participant RS as recall-service
    C->>FE: Start adaptive session
    FE->>API: POST /families/{id}/sessions kind adaptive
    FE->>API: GET /adaptive/next-cue?session_id
    API->>DB: cueable memories, attempt history, sessions since cued
    API->>API: build_features, shared with training
    API->>RS: POST /predict, timeout 2 s
    alt recall-service answers with valid p
        RS-->>API: p for every memory, model version
        API->>API: overdue memories first, then p closest to 0.6
        API-->>FE: memory, hint ladder from verified facts, p, policy adaptive
    else down, slow or malformed reply
        API->>API: log adaptive_fallback
        API-->>FE: baseline next memory, policy baseline_fallback, p null
    end
    C->>FE: hints revealed, outcome, resonance
    FE->>API: POST /attempts with start and end hint level
    API->>DB: recall_attempts row
```

### 6c. Ask → retrieval → LLM → citations

```mermaid
sequenceDiagram
    autonumber
    actor U as Family member
    participant FE as Ask view
    participant API as chat.py
    participant DB as Postgres + pgvector
    participant C as Cache files
    participant L as Chat model
    U->>FE: Where did Mom and Dad meet?
    FE->>API: POST /families/{id}/chat
    API->>DB: embed question, top 5 chunks of THIS family
    API->>API: drop hits below 0.62
    alt no memory left
        API-->>FE: I don't have a memory about that yet, source not_found
    else model allowed: key, consent, not mock, demo limit not reached
        API->>L: memories as quoted JSON with short ids m1..m5
        L-->>API: answer, cited ids, grounded
        API->>API: keep only ids retrieved for this question
        API->>C: record the answer for replay (not in the public demo)
        API-->>FE: answer, citations, source model
    else recorded answer exists for this question and these chunks
        API->>C: read by sha256 of prompt version, question, chunk texts, model
        API-->>FE: answer, citations, source cached
    else
        API-->>FE: top 3 memories with verified date, place, people, source template
    end
    API->>DB: chat_messages, skipped in public demo
    FE-->>U: answer with citation chips that open the memory
```

### 6d. CD deploy to GKE (Milestone 5)

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer
    participant GH as GitHub
    participant CI as ci.yml
    participant CD as cd.yml
    participant WIF as Workload Identity
    participant AR as Artifact Registry
    participant PU as pulumi up
    participant GKE as GKE cluster
    Dev->>GH: merge or push to main
    GH->>CI: lint, tests with 80% coverage gate, Pulumi tests, frontend, docker, browser and system tests
    CI-->>GH: success
    GH->>CD: workflow_run on success (push to main), or workflow_dispatch on main
    CD->>WIF: GitHub OIDC token
    WIF->>WIF: repo id, owner id, ref main, workflow cd.yml or retrain.yml?
    WIF-->>CD: short-lived reminisce-deploy credentials
    CD->>AR: deploy.sh build, images tagged with the commit
    CD->>PU: k8s.sh up, state in GCS, passphrase from Secret Manager
    PU->>GKE: migration Job if db/ changed, then rolling update of the four Deployments
    CD->>GKE: k8s.sh smoke through the public HTTPS URL
    CD-->>GH: run summary with deploy log, cluster status and smoke output
```

`retrain.yml` ends the same way: when its gate promotes a new model it starts `cd.yml` on
`main`, so a model reaches users only through this path. First runs: [CD](https://github.com/raadhayp/ac215_Reminisce/actions/runs/49628608372),
[retraining](https://github.com/raadhayp/ac215_Reminisce/actions/runs/49636806414) (not promoted); the Milestone 4 Cloud Run CD run is in
[`screenshots/`](screenshots/README.md).

---

## 7. API contract summary

Interactive OpenAPI docs: http://localhost:8000/docs (api-service) and
http://localhost:8200/docs (recall-service). Request and response examples:
[`api.md`](api.md). All `/families/{id}/…` routes (and `POST /retrieve`) return 404 for an
unknown family, another family's id, or a private family the caller is not a member of;
`PUBLIC_DEMO=true` makes the marked writes 403 on the demo families (members may still write
to their own private family).

| Method | Route | Request | Response | Since |
|---|---|---|---|---|
| GET | `/`, `/health` | | service name and links; `{status, database}` (503 if Postgres is down) | M2/M3 |
| GET | `/runs/latest` | | data version, commit, model IDs (footer) | M2 |
| POST | `/auth/signup` | `{email, password (8-200), display_name}` | 201 the account + session cookie; 409 e-mail taken; 422 invalid | M5 |
| POST | `/auth/login` | `{email, password}` | 200 the account and its families; 401 (same for unknown e-mail and wrong password); 429 after 10 failures in 15 min | M5 |
| POST | `/auth/logout` | | 204; the session is deleted on the server | M5 |
| GET | `/auth/me` | | `{id, email, display_name, families: [{id, name, role}]}`; `null` if not logged in | M5 |
| POST | `/families` | `{name, focal_person}` | 201 `{id, name, role: owner}`; a private family; 401 if not logged in | M5 |
| POST | `/families/{id}/members` | `{email}` | 202 whether or not the account exists; 403 unless the caller is the owner | M5 |
| GET | `/families` | | `[{id, name, memories, people, focal_person, mine}]`: demo families plus the caller's private ones | M2, `mine` M5 |
| GET | `/families/{id}/people` | | people with aliases, `needs_confirmation` | M2 |
| GET | `/families/{id}/memories[/{event_id}]` | | events with people, media, facts (verified / unverified / conflicts) | M2 |
| POST | `/families/{id}/uploads` (demo 403; off on the public demo unless `PUBLIC_DEMO_UPLOADS=true`) | multipart: `photo`, `notes`, `uploader_name`, optional audio, caption, date, place, people, weight, **`consent_store` (required)**, `consent_external_models` | 202 `{media_item_id, audio_item_id, status, duplicate}`; 400 without consent | M2, consent M4 |
| GET | `/families/{id}/media/{mid}[/status]` | | the file; `{status, error}` | M2 |
| POST | `/retrieve` | `{family_id, query, k}` | `{results: [{event_id, title, score, chunk_text}]}` | M2 |
| GET | `/families/{id}/duplicate-candidates` | `?status` | candidate pairs | M3 |
| POST | `/families/{id}/duplicate-candidates/{cid}/decision` (demo 403) | `{decision, decided_by}` | the candidate | M3 |
| POST | `/families/{id}/sessions` | `{kind: baseline \| adaptive}` | 201 `{id, kind, started_at}` | M2/M3 |
| GET | `/families/{id}/baseline/next-cue` | | memory, position, 4-level hints | M2 |
| GET | `/families/{id}/adaptive/next-cue` | `?session_id` | memory, hints, `p`, `policy` (`adaptive` or `baseline_fallback`), `start_hint_level`; 409 when done | M3 |
| GET | `/families/{id}/recall-predictions` | | p per memory; 503 without recall-service | M3 |
| POST | `/families/{id}/sessions/{sid}/attempts` | `{event_id, hint_level, start_hint_level?, outcome, resonance, response_latency_ms}` | 201 the attempt; 409 if ended | M2, start M4 |
| POST | `/families/{id}/sessions/{sid}/end` | `{stop_reason}` | the session | M2 |
| GET | `/families/{id}/review` | | `{unverified_facts, duplicate_candidates, conflicts, people_to_confirm, recently_confirmed}` | M4 |
| POST | `/families/{id}/facts/{fid}/review` (demo 403) | `{decision: confirm \| reject \| unsure, reviewer_person_id}` | 201 `{review_id, decision, confirmed_fact_id}`; 400 for a focal or foreign reviewer | M4 |
| POST | `/families/{id}/facts/{fid}/review/undo` (demo 403) | `{reviewer_person_id}` | `{review_id, undone_decision, retired_fact_id}`; 409 if nothing to undo or another reviewer decided | M4 |
| POST | `/families/{id}/people/{pid}/confirm` (demo 403) | | the person, `needs_confirmation: false` | M4 |
| POST | `/families/{id}/people/{pid}/merge` (demo 403) | `{into_person_id}` | the kept person with the merged name in `aliases`; 409 unless `pid` needs confirmation | M4 |
| GET | `/families/{id}/media-flags` | `?status` | `[{id, event_title, score, status}]` | M4 |
| POST | `/families/{id}/media-flags/{fid}/decision` (demo 403) | `{decision: ok \| wrong}` | the flag; `wrong` detaches the voice note; 409 if already answered | M4 |
| GET | `/families/{id}/progress` | | `{sessions: [report card], summary + trend, memories}` | M4 |
| GET | `/families/{id}/memories/{eid}/history` | | attempts with credit, `p` now (null if recall-service fails) | M4 |
| GET / POST | `/families/{id}/schedule` | POST `{scheduled_for, kind?, created_by?, note?}` | plans, soonest first; 201 the plan | M4 |
| PATCH | `/families/{id}/schedule/{sid}` | `{status?, session_id?}` | the plan; 422 if empty | M4 |
| GET | `/families/{id}/schedule/suggested` | | `{suggested_date, due: [{title, reason, p}], next_scheduled}` | M4 |
| POST | `/families/{id}/chat` | `{message (1-500 chars), conversation_id?}` | `{conversation_id, answer, citations: [{event_id, title, score}], grounded, model, source}` | M4 |
| recall-service GET | `/`, `/health`, `/model` | | model version, features, data version, W&B run, registry alias, metrics | M3 |
| recall-service POST | `/predict` | `{features}` or `{instances: [...]}` (1-1000) | `{p, half_life_days, model_version}` | M3 |
| data-processor (private) | `GET /health`, `POST /process/{media_item_id}` | | 202; called only by api-service | M2 |

---

## 8. Why the data is hard to get

- **It is clinical-adjacent and private.** The memories are personal photos and voices of
  living people and their families. Anything about cognitive decline is health information.
  We have no clinical partner and no IRB approval, so data from people with dementia is out
  of reach in a semester, and it should be.
- **It needs families, not individuals.** A memory graph needs several relatives telling
  the same events, with their disagreements. Recruiting one person is easy; recruiting a
  family with shared photos is not.
- **Recall data needs time.** The model predicts recall after a gap. A gap takes weeks to
  pass, and each person gives a handful of cues per session. Our pilot's first real recall
  attempts came 18–21 days after the first session: 50 cues from 10 people.
- **Ground truth is unobservable.** Even with real people, no one knows a memory's true
  "strength". A model can only be checked against outcomes, which are noisy and few.

So the project uses three sources, each for what it can do: a **simulator with hidden ground
truth** (trains and evaluates the recall model at scale, under several forgetting rules),
**generated families** (scale and diversity for ingestion, retrieval and the simulator), and
a **real pilot** (a sanity check on the simulator and the logging, never training data at
this size).

---

## 9. How the data was synthesized and matched

### The generator (`src/synthetic-generator`)

One command runs **plan → write → media → truth → validate**, each step file to file
([`synthetic_data.md`](synthetic_data.md)).

- **Plan (code, seeded).** Fixes every fact: families stratified over 12 cultural
  backgrounds, homes in and outside the US, birth decades 1930s–2000s, 5 family structures
  (including single-uploader and friends-only), 12 themes, 4 life periods; and labeled hard
  cases (same event told by two relatives, some with a conflicting year or place; aliases;
  near-miss pairs; sparse items).
- **Write (LLM or template).** Returns only prose (caption, notes, photo prompt, voice
  script) in a narrow schema. In v3 the **writer provider** is drawn per family from three
  (OpenAI, Anthropic, Google; 100 families each), each through its own SDK's structured
  output. A provider without credentials or failing a family twice hands it to the OpenAI
  writer, logged.
- **Personas.** Each uploader gets five narrator traits (verbosity, warmth, detail focus,
  date style, register), sent to the writer as **style sentences only**: they change tone,
  never content. Verbosity is weighted toward short notes because the pilot's descriptions
  are short and uneven (median about 22 words, length CV 0.64) while v2's single writer wrote
  about 72 words every time (CV 0.08).
- **Media.** v2: generated photos and voices. v3 is **text only**: placeholder photos and
  silent voice notes with their scripts, so v3 can still be ingested with stub models at no
  cost.
- **Truth.** Each simulated person's memory strengths and forgetting rule
  (exponential, power law, retrograde gradient), in `data/ground_truth/`, read only by the
  session simulator.
- **Checks (12).** Schema, the collector's consistency rules, narrative quality, life
  period, near-duplicates, per-family and per-dataset isolation, clinical wording, template
  collapse, style diversity, coverage, hard cases; failing families are rewritten or dropped.

| Dataset | Families | Memories | Media | Writers | Status |
|---|---|---|---|---|---|
| seed (git) | 3 | 24 | 25 photos, 12 voices | hand-built | final |
| v2 (`data-v2`) | 30 | 251 | 260 photos, 84 voices | gpt-5-mini | final |
| v3 (`data-v5`) | 299 of 300 planned | 2,399 | placeholders | three providers + personas | final: all 12 checks pass; OpenAI `gpt-6-luna` 104 families (including 5 handed over by Anthropic), Anthropic `claude-haiku-5-5` 95, Gemini `gemini-3.8-flash` 100; 1 dropped (the writer returned the wrong uploads); $1.37 in total ([report](examples/synthetic_report_v3.md)) |

**Synthetic vs real.** [`examples/synthetic_vs_real.md`](examples/synthetic_vs_real.md)
compares length, facts per 100 words, people per memory, first-person share and vocabulary
of v2 and v3 (by writer and persona) against the 50 pilot descriptions, as aggregates only.
v3 notes are shorter and far more varied than v2's and closer to the pilot, though still
longer and less dense than real ones:

| | Mean words | Length CV | Facts / 100 words | First person |
|---|---|---|---|---|
| Real pilot (50) | 28.1 | 0.644 | 12.08 | 0.72 |
| v2 (one writer) | 72.5 | 0.078 | 5.33 | 0.99 |
| v3 (all) | 52.2 | 0.494 | 7.32 | 0.67 |
| v3 Anthropic | 51.3 | 0.526 | 7.46 | 0.69 |
| v3 Gemini | 46.9 | 0.556 | 8.09 | 0.51 |
| v3 OpenAI | 57.9 | 0.401 | 6.63 | 0.80 |

### The simulator's rules (`src/session-simulator`)

A simulated person is built from the hidden truth: each memory's strength, the person's
forgetting rule and profile (healthy baseline, mild decline, moderate decline), day-to-day
noise, a spacing effect (a memory practised too recently gains less), and hint benefits (each
hint level raises the chance of recall). It answers the same cues the app logs
(`unaided`, `hinted` at level 1–3, `missed`) and writes the same `recall_attempts` columns,
so the recall model trains on exactly what the app records. Seed + v2 + v3 give 332
simulated people, 59,760 sessions and 403,264 cues (data version `sim-8567dcad-4da811`).

### Event matching

When a second relative uploads the same event, the processor links it instead of creating a
duplicate memory: chunk similarity **≥ 0.94**, at least one **shared person**, and
**compatible dates** (both a year or finer: within 1 year; decades: within 2). Each
relative's account stays a separate set of facts; disagreeing dates or places become a
conflict group shown to the family, never resolved. The same photo from two relatives is
linked by a perceptual hash when dates are compatible.

Why 0.94 and the date rule: on labeled pairs, similarity alone cannot separate true
duplicates (0.864–0.974) from near-misses (0.897–0.962), so the threshold stays high and the
date rule does the separating. Tightening the year rule from 2 to 1 cut near-miss false
merges from 3/9 to 1/9 and kept 6/9 duplicates linked
([`examples/threshold_calibration.md`](examples/threshold_calibration.md)). Unlinked pairs at
**≥ 0.92** that share a person are logged as duplicate candidates for the family to decide in
Review.

### Photo/voice check

A voice note can be attached to the wrong photo (two were swapped in the pilot). The
processor embeds each photo's scene description and its transcript plus notes, and flags two
photos of the same family for review when their voice notes fit each other's photos better
than their own by a margin of **0.02** (summed cosine). On the pilot it flags 2 of 50 genuine
photos and catches 94 of 100 simulated swaps, including the known one; the absolute threshold
it replaced (0.56) flagged 11 of 50 to catch about 3 in 4
([`architecture.md`](architecture.md#photo-and-voice-check-milestone-4)).

### Real data: the pilot and its follow-up

10 healthy adults (`pilot-01` … `pilot-10`) each gave 5 photos, a written description and a
recording (`data-v3`; aggregates in [`examples/pilot_summary.md`](examples/pilot_summary.md)).
18–21 days later each saw their 5 photos again on a recorded call (wave 2). The calls were
transcribed **locally** (faster-whisper; no audio left the laptop), cut into memories,
scored by rules and an OpenAI model that sees only verified facts, then scored again blind by
a Claude model, with disagreements adjudicated against the written rubric (`followup.py`).
**No person reviewed the rows** (there was no team time before the deadline); they are recorded
as `scored_by: llm-crosschecked` and loaded with `--allow-unconfirmed`. Protocol choice and deviations:
[`collection/followup_protocol_variants.md`](collection/followup_protocol_variants.md);
results: [`collection/followup_results.md`](collection/followup_results.md).

---

## 10. Model selection

**The rule** ([`model_selection.md`](model_selection.md), committed before the
experiments): lowest validation log-loss among each family's best tuned run; ECE at most
0.05; within 0.005 the simpler model wins (HLR < logistic < MLP < LightGBM); the winner
must beat the per-memory rate on AUC. The data is split by family 60/20/20.

**Experiments** (all logged to W&B; [`examples/experiments.md`](examples/experiments.md) for
v2, [`examples/experiments_v3.md`](examples/experiments_v3.md) for v3):

| | Question | v2 (M3, 33 people) | v3 (M4, 332 people) |
|---|---|---|---|
| E1 | which model family? | logistic 0.665 / MLP 0.666 / LightGBM 0.651 val AUC | LightGBM 0.663 / MLP 0.660 / logistic 0.656; HLR fails calibration (ECE 0.111) |
| E2 | which features matter? | counts → + memory → + graph helps a little | not rerun |
| E3 | tuning sweeps | 41 runs; logistic within 0.005 of LightGBM | four parallel Vertex AI custom jobs, one per family; best val log-loss LightGBM 0.6322, MLP 0.6330, logistic 0.6386, HLR 0.6979 |
| E4 | wrong forgetting assumptions | trained on exponential only | trained on each rule, tested on all three: training on exponential families transfers (MLP ECE ≤ 0.023 on the other rules); training on retrograde-gradient families does not (MLP ECE 0.082–0.105) |
| E5 | more data | gains flatten after half the families | MLP val AUC 0.653 (25% of 198 training families) → 0.660 (50%) → 0.664 (100%): still rising, slowly |
| Selected | | logistic (C = 0.001), test AUC 0.633, ECE 0.041 (ceiling 0.725) | **MLP** (one hidden layer of 64, alpha 0.01), test AUC 0.675, log-loss 0.624, ECE 0.011 (ceiling 0.730) |

**v2 vs v3, honestly** ([`examples/experiments_v2_v3.md`](examples/experiments_v2_v3.md)).
The recall model's features come from the *plan* (dates, life period, emotional weight,
number of verified facts, people, conflicts, voice-note presence, graph connectivity) and the
simulator's outcomes, **never from the prose**. So the three writers and personas do **not**
reach the recall model: a template-written v3 and an LLM-written v3 give it the same rows.
The model's gains (test AUC 0.633 → 0.675, ECE 0.041 → 0.011) come from **ten times more
simulated people and timelines**. Text diversity matters where text is read (retrieval,
Ask, event linking) and is measured there and against the pilot (§9).

**The selected model changed.** With 33 simulated people the rule picked logistic
regression; with ten times the data it picks an MLP. The MLP and LightGBM are within the 0.005
tie band (LightGBM has the lowest validation log-loss, 0.6322 vs 0.6330), so the simpler MLP
wins; tuned logistic regression (0.6386) falls outside the band. This answers the M3 point that
sparse data limited model sophistication: with more data a more flexible model is worth it,
though the gain over logistic is small. The MLP beats the per-memory rate on validation AUC
(0.664 vs 0.619). Every run is in W&B (links in
[`examples/experiments_v3.md`](examples/experiments_v3.md)).

**What is served.** The MLP. Vertex AI pipeline run `reminisce-recall-20261201235735` retrained
it on v3 (`sim-8567dcad-4da811`, the experiments' data) and got the selection's validation
numbers again (AUC 0.664, log-loss 0.633, ECE 0.011), so the result reproduced. The register
gate also requires beating production's validation log-loss. The evaluate step re-scores the
current production model (the M3 logistic, `recall-logistic:v18`) on the run's own validation
rows: AUC 0.654, log-loss 0.640. The MLP beat it and was promoted (`recall-mlp:v39`); recall-service
serves `mlp-sim-8567dcad-4da811-kn9ivuvw` (on Cloud Run from M4; the GKE deployment reads the
same `production.json` pointer). Test AUC stays 0.675. Caveat:
the split cuts families by hashed order, so adding v3 moved 4 of the logistic's v2 training
families into this validation set, which favours the logistic; the MLP still won. A
fixed-threshold hash split would prevent this; it is still future work.

**What the follow-up shows.** The M3 logistic model's predictions for the 50 real cues (it was
production when they were scored; the MLP has not been scored on them) are a sanity check, not an evaluation (n = 50, healthy adults, near the ceiling).
Every real cue was recalled unaided (observed rate 1.0); the model's mean predicted p was
0.512, Brier 0.238, log-loss 0.670, and AUC cannot be computed with one outcome class. The
model under-predicts this population by a wide margin: a calibration gap for healthy young
adults on recent memories, which supports calibrating on real data (future work). The rows are
model-scored with a cross-check, not human-reviewed.

---

## 11. Evaluation

### Per session: a report card

`reminisce_common.scoring` scores every practice session (a session with at least one cue),
simulated or real, with one definition:

| Field | Definition |
|---|---|
| recall credit | per cue: unaided 1.0, hint 1 = 0.67, hint 2 = 0.33, hint 3 = 0.1, missed 0 |
| unaided rate, mean hint level, hint cost | shares and means over the session's cues (missed counts 4 in hint cost) |
| resonance | high / medium / low shares among rated cues |
| median latency | response time |
| coverage | every memory practised in the last 5 sessions |
| composite | 0.6 × recall + 0.2 × high-resonance share + 0.2 × (1 − hint cost / 4); 0 if coverage is broken |

The Progress view shows the same card per real session (labeled "recall support").

### Overall

- **Model quality** on held-out families: AUC, log-loss, Brier, ECE and a reliability curve,
  with the simulator's own hidden probability as the ceiling.
- **Policy quality**: adaptive vs fixed-hint baseline vs random on the same simulated people
  and seeds, paired differences with bootstrap 95% CIs, by forgetting rule and profile, and a
  sensitivity check on the composite weights. On v3 (1,340 held-out units), selection-only
  adaptive still beats the baseline, but by only +0.002 [+0.001, +0.003] (M3: +0.012
  [+0.008, +0.015] on 140 units): the gain shrank and is now tiny. The pre-registered
  hint-start policy loses again (−0.271 [−0.275, −0.267]). The default stays selection only
  (every cue starts at the open prompt).

### Per memory (new in M4, targets set before the v3 results)

| Metric | Target | v3 |
|---|---|---|
| Per-memory calibration: \|mean predicted − observed\| for memories with ≥ 10 cues | median ≤ 0.10, 90th percentile ≤ 0.20, ≥ 60 % within 0.10 | 0.063, 0.135, 76.6 % (met) |
| Recall by life period and emotional weight: predicted − observed per group (≥ 500 cues) | ≤ 0.05 in every group | every group within 0.014 except recent memories: −0.050 (predicted 0.499, observed 0.549; just outside, **not met**) |
| Per-memory trajectory: predicted vs observed change, first to last third of cues | correlation ≥ 0.5, MAE ≤ 0.15 | 0.172, 0.189 (**not met**) |

The trajectory target is missed: the model tracks a memory's level well but not its change
within a run (it predicts the average change, 0.072 vs 0.065 observed, but not which memories
change). Our guess, not yet tested, is that much of the within-run change comes from the
simulator's day-to-day noise, which no feature can see. This is the main open modelling item,
together with the under-prediction for recent memories (Milestone 5 went to deployment,
accounts and automated retraining instead).

### The follow-up wave (real data)

Per memory: outcome, hint level, latency, resonance, and "evolve and connect" counts
(verified details recalled and dropped, new details, links to other memories), compared with
the simulated healthy-baseline profile at the same 18–21 day gap.
Results from `scripts/followup_eval.py` (aggregates only; rows scored by two models with
rubric adjudication, not human-reviewed; details in
[`collection/followup_results.md`](collection/followup_results.md#results)):

| | Value |
|---|---|
| Unaided rate | 1.0 (50 / 50; 47 / 47 where the notes were not seen); every hint level 0, as observed |
| Median latency; gap | 4.6 s; 18.4–20.5 days |
| M3 logistic model (production then), mean predicted p | 0.512 (Brier 0.238, log-loss 0.670; no AUC: one class) |
| Simulated healthy baseline, unaided rate | 0.44 (0.483 for memories from the last 10 years) |
| Verified facts per memory; recalled | mean 4.72; mean 3.08 |
| Share of verified facts recalled | mean 0.67, median 0.71 (by order shown: 0.687, 0.629, 0.693, 0.677, 0.648) |
| Memories with a dropped fact | 82 % |
| New details per memory | mean 6.9; every memory had at least one |
| Links to other memories | 0 |

These healthy young adults are at the ceiling, and both the model (0.51) and the simulator
(0.44) under-predict them. With n = 50 and one outcome class this is a sanity check, not an
evaluation; fact-level recall (0.67) is the more informative signal. No clinical or
diagnostic claim follows from it.

---

## 12. Privacy, consent and safety

- **Verified facts come only from families.** Model outputs are stored as unverified; a
  database constraint enforces it; review creates a verified copy credited to a named family
  member (never the person the memories are about); conflicts are shown, never resolved.
- **Consent per upload.** The upload form requires consent to store and use the memory
  (400 otherwise) and asks separately about outside AI services. The processor calls an
  external model only if the family allows it **and** the upload did not say no; otherwise
  it uses recorded or stub outputs. Ask uses the same family consent.
- **Metadata stripping.** Photos are re-encoded from pixels on the server (and by the intake
  CLI), so EXIF/GPS is never stored.
- **Family scoping.** Every query is scoped by `family_id`; every route has a cross-family
  404 test; Ask can only cite memories retrieved for that family and that question.
- **Private families (M5).** A family created by an account is private (`families.is_private`):
  only its members see it, and anyone else gets the same 404 as for a family that does not
  exist. Passwords are stored as scrypt hashes, sessions as SHA-256 hashes of random tokens in
  an HttpOnly, SameSite=Lax cookie (Secure, `__Host-` name over HTTPS); login answers do not
  reveal which e-mails have accounts, and repeated failures for one e-mail are throttled.
  Cross-site writes are refused by an Origin check. Details in
  [`architecture.md`](architecture.md#security).
- **Prompt injection.** Memory text goes to the chat model as quoted JSON data with a "data,
  not instructions" system rule; output is a fixed schema; citations are validated against
  the retrieved ids; a test feeds a note containing an instruction.
- **Real data stays private.** Pilot media live only in a private bucket through DVC, never
  in git or the cloud deployment; docs report aggregates only; participants appear only as
  `pilot-01` … `pilot-10`. Follow-up recordings never leave the team laptop. Committed
  screenshots use synthetic families only. CI and retraining never read the DVC remote,
  because it holds the pilot data; retraining uses recorded simulator inputs.
- **Ground truth is read only by the simulator**, so the system cannot learn its own
  simulator's assumptions; the API never reads it and the UI never shows it.
- **The public demo** (`PUBLIC_DEMO=true`) is read-only for the demo families: uploads and
  review decisions return 403. Members of a private family may review and run sessions on it,
  but uploads stay off for everyone unless `PUBLIC_DEMO_UPLOADS=true`, since sign-up is open
  and photos of real people need consent, retention and abuse limits first. Ask calls
  the model at most `PUBLIC_DEMO_CHAT_DAILY_LIMIT` times a day and stores nothing, scheduling stores no free text, and a session's stop reason is
  kept only if it is one the app sends. The deployed demo families are synthetic.
- **No clinical claims.** Copy talks about practice and recall support; the generator's
  checks reject clinical wording in synthetic text.
- **Logs** carry ids, steps and timings, never memory text, questions, answers or names.

---

## 13. Code organization

The repository separates **frontend**, **backend** and **data science**, with one shared
package so the backend and the data-science code compute features, scores and chunks the same
way.

| Area | Folder | What is in it |
|---|---|---|
| Frontend | `src/frontend/` | React app (`src/App.jsx`, `src/api.js`, `src/tabs/*` one per view, `src/components/*` design system), nginx config, Vitest unit tests next to the code, Playwright tests in `e2e/` |
| Backend: API | `src/api-service/` | FastAPI app (`main.py`, with the Origin check) and one router per area: `auth` (accounts, sessions, private families, members), `uploads`, `retrieval`, `sessions`, `adaptive`, `duplicates`, `review`, `media_flags`, `clinician` (progress), `schedule`, `chat`; `deps.py` (connection, logged-in account, family access, public-demo rule), `queries.py` (shared reads), `hints.py`, `prompts/chat_v1.md` |
| Backend: ingestion | `src/data-collector/`, `src/data-processor/` | collector (validate, consent, register, data version, intake CLI, follow-up CLI); processor (`models.py` adapter, `orchestrator.py`, pure `steps/`) |
| Backend: serving | `src/model-deploy/` | recall-service (`/predict`, `/model`) |
| Shared | `src/common/reminisce_common/` | config, family-scoped db helpers, logging, embeddings, schemas, storage, validation, `features.py`, `policy.py`, `scoring.py`, `chunks.py`, `dates.py`, `names.py` |
| Data science | `src/synthetic-generator/`, `src/session-simulator/`, `src/model-training/`, `src/ml-workflow/` | data generation, simulation, trainer + experiments + evaluation + Vertex jobs, the Vertex AI pipeline |
| Infrastructure | `src/deployment/`, `docker-compose.yml`, `db/`, `.github/workflows/`, `.pre-commit-config.yaml` | `src/deployment/pulumi/` (the GKE cluster and workloads: `cluster.py`, `workloads.py`, `settings.py`, tests with mocks; see its [README](../src/deployment/pulumi/README.md)); `scripts/` (`gke_setup.sh` one-time IAM, `k8s.sh` up/smoke/status, Cloud Run, SQL and monitoring scripts); local stack; schema + migrations (`m5.sql`: accounts); CI, CD and retraining workflows; pre-commit hooks |
| Tooling and evidence | `scripts/`, `tests/system/`, `docs/` | demos, checks, reports; HTTP system tests; documentation and screenshots |

Each Python service has its own Dockerfile, `pyproject.toml` and `uv.lock`, so dependencies
are pinned per service; tests live in each service's `tests/` folder.

---

## 14. Limits and future work

**Limits now**

- The recall model is trained and evaluated on simulated people; the real follow-up (50 cues,
  healthy adults) is a sanity check only, and both the model and the simulator under-predict
  it (0.51 and 0.44 vs 1.0).
- The follow-up rows are model-scored with a blind second-model cross-check; no person
  reviewed them.
- The real follow-up was scored with the M3 logistic model, not the MLP now served; the
  adaptive gain on v3 is tiny (+0.002); the per-memory trajectory target and the recent-memory
  group target are not met.
- Two memories decided "same" are recorded but not merged; the photo/voice check only sees
  swaps inside one family, not a voice note that belongs to no photo.
- Uploads are off on the public demo by default (`PUBLIC_DEMO_UPLOADS=false`), so a private
  family in the cloud can review, plan and practise but not add photos; real data still goes
  through a local run. Adding a member needs the person to have an account already; no
  invitation e-mail is sent, and there is no password reset.
- The retraining workflow has run on GitHub once, by hand ([run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/49636806414)); its push trigger and
  the redeploy after a promotion have not been exercised there yet.
- Not built on purpose: drift monitoring on predicted p (waived by the teaching staff),
  Kubernetes NetworkPolicies, a separate service account for retraining, GKE dashboards
  ([`decisions_m5.md`](decisions_m5.md#deliberately-not-done)).
- Known issues are listed in the README ("Known issues and limitations").

**Future work**

- Linking in three bands (auto-link, ask the family, keep separate) recalibrated from Review
  decisions.
- A fixed hash threshold per split, so a family keeps its split across data versions.
- Calibrate the recall model and the simulator on real data (the follow-up shows both
  under-predicting healthy adults' unaided recall).
- Wave 3 of the follow-up as an A/B test of protocol variants
  ([`collection/followup_protocol_variants.md`](collection/followup_protocol_variants.md)).
- The LLM-from-history baseline and the Duolingo method check
  ([`evaluation_plan.md`](evaluation_plan.md#moved-to-milestone-5)).
- Uploads in the cloud for private families, once consent records, retention and abuse limits
  are in place; invitations and password reset by e-mail.
