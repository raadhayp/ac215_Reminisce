# Milestone 4 presentation: slide content

Content for the 15-minute TF presentation (slides built by the team). It leads with a live
demo of the whole user experience and how each screen talks to the API and the models, then
CI/CD and testing, then the W&B results, the follow-up sessions and monitoring, then what is
next. A recorded backup demo script and a two-sentence Q&A crib are at the end.

Timing: about 6 minutes of demo, 7 minutes of slides, 2 minutes spare.

Before the talk: `make run` (mock mode), check http://localhost:3000, open the API docs at
http://localhost:8000/docs in a second tab, record at least 3 practice sessions for
`fam-okafor` (so Progress and Schedule have data), and have the CI run page, the CD run, W&B
and the Cloud Monitoring dashboard open in tabs.

---

## Slide 1: Reminisce: a memory companion for brain health

- Families share photos and voice notes; Reminisce builds a **family-verified memory graph**.
- A companion runs **recall sessions**; a learned recall model picks the next memory.
- Families and caregivers see **practice over time**, plan sessions, and **ask** the memories.
- Healthy adults are the baseline; early cognitive decline is the motivation. Not a medical
  device, no diagnosis.

Figure: `docs/screenshots/m4_memories_phone.png` next to `m4_session_desktop.png`.
Speaker note: one story, said once: brain health across the cognitive spectrum. Then go
straight to the demo.

## Slide 2: What Milestone 4 added

- A mobile-first app with two roles: Family (Upload, Review, Memories, Ask, Search) and
  Sessions (Session, Progress, Schedule).
- Ask with citations; Review of model suggestions; Progress and scheduling.
- Tests for API and frontend, CI with a 50% gate, CD to Cloud Run.
- 10× synthetic data from three LLM providers; the pilot's real follow-up sessions.

Figure: a 2×4 grid of the M4 phone screenshots.
Speaker note: "We'll show all of this live, then the numbers."

## Slides 3–6: Live demo (about 6 minutes)

Run in the browser at phone width (devtools device toolbar, 390 px) for the Family role, then
desktop width for Sessions. For each screen, say what it calls and which model answers.

### Slide 3 (demo, Family role): share and verify

| Step | Do | Say (API and model) |
|---|---|---|
| 1 | Upload on `fam-russo`: choose a photo, record a short voice note, type two sentences, tick "Keep and use", leave "outside AI services" off, submit | `POST /families/{id}/uploads`: consent is required (400 without it); the photo is re-encoded from pixels, so GPS is gone; the processor is called and the status is polled |
| 2 | Watch "Processing…" turn into "Memory added" | the processor transcribes (whisper-1), describes the scene and extracts the event (gpt-6.1-terra), all **replayed** in mock mode; with consent off it would use stub outputs. Code, not the model, decides what is verified |
| 3 | Review: pick the son as reviewer, Confirm one *AI guess* | `POST …/facts/{id}/review`: a **new verified copy** credited to the reviewer; the model fact stays unverified; the memory's search chunk is rebuilt in the same transaction |
| 4 | Memories: open that memory | the confirmed detail now shows ✓ with who said it |

Figure (fallback if live fails): `m4_upload_phone.png`, `m4_review_desktop.png`.

### Slide 4 (demo, Family role): ask the memories

| Step | Do | Say |
|---|---|---|
| 1 | Ask: tap the suggested question "Where did Mom and Dad meet?" | `POST /families/{id}/chat`: embed the question, top 5 chunks **of this family only**, drop those below cosine 0.62 |
| 2 | Point at "From your family's memories" and the citation chips; open one | the model sees only those memories as quoted data, cites short ids that we map back; ids it was not given are dropped. Locally and in the cloud this is a **recorded** answer (`source: cached`) or the template; no key needed |
| 3 | Ask "How do I fix a flat bicycle tire?" | nothing passes the floor, so no model is called: "I don't have a memory about that yet" |

Figure: `m4_ask_desktop.png`, `m4_ask_citation_desktop.png`.

### Slide 5 (demo, Sessions role): a recall session

| Step | Do | Say |
|---|---|---|
| 1 | Switch to Sessions, choose Adaptive, Start | `POST /sessions`, then `GET /adaptive/next-cue` |
| 2 | Point at the predicted chance | the API builds features with the **same function as training**, asks recall-service for p, and picks an overdue memory first, else p closest to 0.6. If recall-service is down or slower than 2 s, the badge says the baseline order is used instead (`baseline_fallback`) |
| 3 | Show hint 1, choose "With hint 1", rate "strongly" | hints come only from verified, undisputed facts; the outcome choices follow the hints shown, so "on their own" is only possible at the open prompt; the attempt stores start and end hint level |
| 4 | End session | sessions end when the view closes, so abandoned sessions do not skew spacing |

Figure: `m4_session_desktop.png`.

### Slide 6 (demo, Sessions role): progress and planning

| Step | Do | Say |
|---|---|---|
| 1 | Progress on `fam-okafor` | `GET /progress`: one report card per practice session, scored by the **same code** as the simulator's evaluation (`reminisce_common.scoring`); wording is "recall support", not a health measure |
| 2 | Tap a memory | `GET /memories/{id}/history`: every attempt plus the model's p now |
| 3 | Schedule: read the suggestion, Start now | `GET /schedule/suggested`: at least 2 days after the last session; due = not practised in 4 sessions, then p below 0.6; Start now creates a session and links the plan |
| 4 | Toggle dark mode (optional) | design tokens; 0 axe violations in both themes at phone and desktop size |

Figure: `m4_progress_desktop.png`, `m4_schedule_phone.png`.

## Slide 7: How the screens talk to the API and the models

- Browser → nginx `/api` → api-service only; the API calls Postgres, the processor,
  recall-service and the chat model.
- Every model sits behind one adapter with **record/replay**: the whole app, CI and the cloud
  run with no key.
- Optional parts degrade: recall-service → baseline order; chat model → recorded answer →
  template; processor down → item stays pending.

Figure: the solution-architecture diagram and sequence 6c (Ask) from `docs/design.md`.
Speaker note: this is the slide for "how does the frontend connect to the models" (M3 feedback).

## Slide 8: Frontend design

- Mobile first: header + bottom tab bar on phones, side navigation on desktop.
- Calm "family album" look; photos are the only vivid thing; large targets (48 px).
- No UI library: design tokens + our own small components; native `<select>`, radios and `<dialog>`.
- Accessibility: labels on every control, live regions, 3 px focus ring, axe in the E2E tests.

Figure: `m4_memories_desktop.png` beside `m4_memories_phone.png`; `m4_progress_dark_desktop.png`.

## Slide 9: Testing

- Pyramid: unit → integration (real Postgres + pgvector, FastAPI `TestClient`) → system
  (the compose stack over HTTP and in a real browser).
- 413 Python tests in 9 services; 125 Vitest tests; 11 Playwright flows × desktop + phone with
  axe; 6 HTTP system tests.
- Coverage: api-service 98%, backend services 58–99%, frontend 97.0%; gate 50% per service,
  70% shown as the M5 target.
- Family scoping and provenance tested on every route; synthetic data only.

Figure: the coverage table from `docs/testing.md` or the CI run-page summary.
Run page: https://github.com/raadhayp/ac215_Reminisce/actions/runs/46817388625 (screenshot it live in the browser for the slide).

## Slide 10: CI/CD

- CI on every push/PR: lint, 9 pytest jobs with JUnit + 50% gate, frontend (ESLint, Vitest,
  build), Docker builds, generated-data ingest, Playwright + HTTP system tests on the stack.
- CD (`cd.yml`): after CI passes on `milestone4`, build → migrate → deploy → smoke test.
- No keys: Workload Identity Federation, accepted only for this repo's `cd.yml` on the deploy
  branch.
- M5: same workflow, `main` → Kubernetes.

Figure: sequence 6d from `docs/design.md`; the CD run page.
CD runs: https://github.com/raadhayp/ac215_Reminisce/actions/runs/46816708140 (first, by hand) and https://github.com/raadhayp/ac215_Reminisce/actions/runs/46820994666 (started automatically by CI). App after CD: `docs/screenshots/m4_cloud_session_desktop.png`.

## Slide 11: 10× synthetic data, honestly

- v3: 300 families (10× v2), written by OpenAI, Anthropic and Google models; a persona per
  uploader (verbosity, warmth, detail focus, date style, register) that changes style only.
- 299 of 300 families written (1 dropped by the checks); OpenAI 104 (5 handed over by
  Anthropic), Anthropic 95, Gemini 100; all 12 checks pass; $1.37 in total, text only.
- The recall model never reads the prose, so writer diversity does **not** change it; its
  gains come from 10× more simulated people (332, 403k cues).
- Text diversity is measured where text is read: length CV 0.494 (v2 0.078, pilot 0.644);
  facts per 100 words 7.32 (v2 5.33, pilot 12.08). Closer to real, still wordier.

Figure: the real, v2, v3 and per-writer rows of `docs/examples/synthetic_vs_real.md`.

## Slide 12: W&B: v2 vs v3

- Same pre-registered rule; E3 tuning as four parallel Vertex AI jobs.
- **The selected model changed:** logistic (v2) → MLP, one hidden layer of 64 (v3); MLP and
  LightGBM tie within 0.005, the simpler MLP wins. More data buys a more flexible model.
- v2 → v3: test AUC 0.633 → 0.675, ECE 0.041 → 0.011; ceiling 0.725 → 0.730.
- **The adaptive gain shrank:** selection-only vs baseline +0.012 → +0.002 [+0.001, +0.003];
  the pre-registered hint-start policy still loses (−0.271).
- Per-memory: calibration met (median gap 0.063); recent memories just miss (−0.050);
  trajectory not met (0.17 vs 0.5). The MLP is now served: the pipeline reproduced it on v3 and the gate promoted it.

Figure: the E1/selection table in W&B and `docs/examples/figures/v3/calibration_test.png`.
The W&B project is private; show the committed tables in `docs/examples/experiments_v2_v3.md` (or W&B live, signed in).

## Slide 13: Real follow-up sessions

- 10 pilot participants saw their 5 photos again 18–21 days later (50 cues).
- Why this protocol: of the TF's variants, only re-cueing the same photos gives labels on the
  model's scale; the others are planned as a wave-3 A/B.
- Local transcription (no audio leaves the laptop); scored by an OpenAI model, then blind by a
  Claude model, disagreements adjudicated against the rubric. **No person reviewed the rows**
  (`llm-crosschecked`); say so. Deviations documented (no hints were read, so every hint level
  is 0 as observed).
- Results: every cue recalled unaided (50 / 50; median latency 4.6 s). The model predicted
  0.51 (Brier 0.238) and the simulator 0.44: both under-predict healthy young adults at the
  ceiling, a calibration gap for M5. About two thirds of verified facts came back per memory
  (0.67); 82 % dropped at least one; every memory gained new details (mean 6.9); no links.
- n = 50 with one outcome class: a sanity check, not an evaluation. No clinical claims.

Figure: the method table from `docs/collection/followup_results.md`.

## Slide 14: Monitoring

- Cloud Logging JSON logs; request logs carry paths only, never memory text or questions.
- Log-based metrics: errors, prediction latency, predicted p, adaptive fallbacks, and new for
  Ask: answers by source and ungrounded questions.
- Dashboard with 7 charts and a 5xx alert.

Figure: the "Reminisce (M3)" dashboard; Metrics Explorer on `chat_requests` by source.
Figure: `docs/screenshots/m4_cloud_monitoring.png` (drawn from Cloud Monitoring data with the API; the live dashboard is in the console).

## Slide 15: Limits and Milestone 5

- The processor moved off gpt-5-mini (shuts down Dec 11) to gpt-6.1-terra; replay cache re-recorded.
- Kubernetes with manual scaling; CD `main` → K8s; coverage gate to 70%.
- Login, so real families can upload in the cloud; linking in three bands from Review
  decisions.
- Drift monitoring on predicted p; wave-3 A/B follow-up.
- Calibrate the model and the simulator on real data (both under-predict the pilot: 0.51 and
  0.44 vs 1.0); the follow-up rows are model-scored, not human-reviewed.

Speaker note: name two limits ourselves (the trajectory target, and that no person reviewed
the follow-up rows) before the TF asks.

---

## Recorded backup demo (2–3 minutes)

Record at 1440×900 in the browser with the phone emulator for the first half. No voice-over
needed; captions in brackets.

1. (0:00) Memories on `fam-russo`, phone width. [A family's memories as prints; ✓ verified,
   ○ model guess.]
2. (0:10) Upload: photo, record 5 s, two sentences, consent, submit; status turns to "Memory
   added". [Consent required; location data removed; models replayed.]
3. (0:40) Review: the son as reviewer, Confirm one suggestion; open the memory in
   Memories and show the new ✓. [Only family confirmations become facts.]
4. (1:05) Ask: tap "Where did Mom and Dad meet?", open a citation; then type "How do I fix a
   flat bicycle tire?". [Answers only from this family's memories.]
5. (1:30) Desktop width, Sessions: Adaptive session, Start; show the predicted chance; reveal
   hint 1; record "With hint 1"; next memory; End. [The recall model picks the memory.]
6. (2:05) Progress on `fam-okafor`: chart, a session card, one memory's history. [Recall
   support, not a health measure.]
7. (2:25) Schedule: the suggestion with memories due; Start now opens the session.
8. (2:40) End on the API docs at `/docs` scrolled to the `chat` route.

---

## Q&A crib (two sentences each)

1. **Why is the frontend's Ask answer the same each time?** Locally and in the cloud there is no
   API key, so Ask replays answers recorded once with the real model, keyed by the question and
   the retrieved memory text. Anything not recorded gets the template answer, which lists the
   matching memories with their verified facts.
2. **How does Ask avoid making things up?** The model sees only the retrieved memories of this
   family, as quoted data, and must cite them by short ids. We drop any citation it was not
   given and mark answers without a valid citation as not grounded.
3. **What about prompt injection in family notes?** Memory text is passed as JSON data with a
   "data, not instructions" rule and a fixed output schema. A test plants an instruction in a
   note and checks the answer and citations do not change.
4. **What happens when a family member confirms a detail?** We add a new verified fact credited
   to that person and keep the model's fact as unverified, so provenance stays true. The
   memory's search chunk is rebuilt in the same transaction.
5. **Why can't the person themselves confirm?** The focal person's recall is what sessions
   practise, so their memories are verified by relatives. The API returns 400 if the reviewer
   is the focal person or not in the family.
6. **How do you know one family can't see another's data?** Every query goes through a helper
   that refuses family-scoped SQL without a family id. Every route has a test that another
   family's id returns 404, and Ask has a no-cross-family-citation test.
7. **Where does the recall model's p come from in a session?** The API builds 17 features with
   the same function used in training and calls recall-service. If it is down or slower than
   2 seconds, the session continues in the baseline order and logs a fallback.
8. **Why does every cue start at the open prompt?** The pre-registered hint-start policy lost
   to the baseline on the credit-based score, again on v3 (−0.271). Selection only wins and is
   the default, though on v3 its gain is tiny (+0.002).
9. **Did the three LLM writers improve the recall model?** No, and we say so: the model's
   features come from the plan, not the prose. Its gains come from ten times more simulated
   people; text diversity is measured against the pilot instead.
10. **Why did the selected model change to an MLP?** With ten times the data the tuned MLP
    and LightGBM beat logistic regression by more than the 0.005 tie band, and the rule takes
    the simpler of the two. It is the M3 "sparse data limits sophistication" point, answered.
11. **How did the MLP get to production?** Through the pipeline's register gate. A Vertex AI
    run retrained it on v3 and got the experiment's numbers again (val AUC 0.664, log-loss
    0.633). The gate re-scores the old logistic model on the same validation rows (log-loss
    0.640), the same rows for both. Caveat: adding v3 moved 4 of the logistic's training
    families into validation, which favours it; the MLP still won, and Cloud Run serves it.
12. **What does the follow-up add if healthy adults recall almost everything?** It checks that
    our logging, scoring and simulator match real people at a known gap. They did not: every
    cue was unaided, while the M3 logistic model predicted 0.51 and the simulator 0.44, a calibration gap
    for this group. The per-memory detail counts (0.67 of verified facts recalled) are where
    change shows. The scores come from two models cross-checked against the rubric, not from a
    person; we say that as a limitation.
13. **Why that follow-up protocol?** Only re-cueing the same photos gives an outcome on the
    model's scale. The other variants are planned as a wave-3 A/B within each person.
14. **Were hints really all zero?** No hint was audible in any recording, so we coded what
    happened, level 0, rather than invent levels. Wave 3 runs the app's session screen so hints
    are exercised.
15. **How do you protect pilot data?** Media and rows live only in a private bucket through
    DVC, never in git or the cloud, and docs show aggregates only. The follow-up audio never
    left the laptop because we transcribed it locally.
16. **What is your test coverage?** 98% on the API, 58–99% on the other backend services, 97.0%
    on the frontend. CI fails any Python service under 50%.
17. **What is a system test here?** The whole compose stack in mock mode, driven by Playwright
    on desktop and phone and by HTTP tests. They cover upload, review, Ask, sessions, schedule
    and progress, with an accessibility check on every view.
18. **How does CD authenticate?** GitHub's OIDC token is exchanged through Workload Identity
    Federation, so there is no key file. The provider accepts only this repository's `cd.yml`
    on the deploy branch.
19. **Why a separate cd.yml?** It runs only after the whole CI passed, with its own minimal
    permissions. It deploys images tagged with the commit, migrates, deploys and smoke-tests.
20. **Has CD run?** Yes: https://github.com/raadhayp/ac215_Reminisce/actions/runs/46820994666, started by CI on `milestone4`
    (the default branch). It runs after every green CI on that branch; the same steps also run
    from a laptop with `make deploy`.
21. **What do you monitor?** Errors, prediction latency, the predicted-p distribution, adaptive
    fallbacks, and Ask answers by source and ungrounded questions. A 5xx alert e-mails us.
22. **What breaks on December 11?** Nothing: the processor's gpt-5-mini calls already moved to
    gpt-6.1-terra, and the replay cache was re-recorded with it.
23. **How does the photo/voice check work?** We embed each photo's scene description and what
    the family said about it, and flag two photos of the same family when their voice notes fit
    each other's photos better than their own. On the pilot it catches 94 of 100 swaps and
    flags 2 of 50 genuine photos for a quick check.
24. **Is the scheduling clinical?** No: it suggests a date at least two days after the last
    session, with memories not practised recently or predicted below 0.6. No reminders are sent
    and nothing is a health measure.
25. **Why no login?** Accounts and permissions are Milestone 5; that is why the cloud holds only
    synthetic families and the demo is read-only. The role switch only changes which views show.
26. **What would you do with more time?** Score the served MLP on the real follow-up, have a person
    review the 50 follow-up rows, and build the three-band linking from Review decisions. Then Kubernetes and drift monitoring in M5.
