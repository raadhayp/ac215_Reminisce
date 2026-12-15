# Milestone 4 decisions

One line each: decision; alternatives; why. Milestone 3 decisions are in
[`decisions_m3.md`](decisions_m3.md); Milestone 2 decisions in
[`architecture.md`](../architecture.md#design-decisions-milestone-2).

## Foundation and schema

- The chunk builder moved to `reminisce_common/chunks.py` and is shared by the processor and the API; alternatives: the API calls the processor to rebuild a chunk, or keeps a copy of the template; after a review the API must rebuild the chunk in the same transaction, and one template means search and Ask never see two versions of a memory.
- A chunk leaves out any model fact whose latest review is a rejection; alternative: delete the rejected fact; the fact and its review stay as a record, but Ask and search can no longer cite it.
- Schema changes go in idempotent `db/migrations/m4*.sql` files (`IF NOT EXISTS`), applied by compose, the test reset and the cloud `db-init` job; alternatives: edit `init.sql`, a migration tool (Alembic); Cloud SQL already has a database that `init.sql` would skip, and plain SQL files need no new framework.
- `recall_attempts.start_hint_level` is a new nullable column sent by the Session view; alternative: infer the start from the end level; the recall label needs the start, and older clients keep working with NULL.

## Review and consent

- Confirming a model fact adds a new verified `family_upload` fact credited to the reviewer; the model fact stays unverified; alternative: flip `verified` on the model fact; provenance stays true (a model said it, a person confirmed it) and the database constraint still holds.
- The reviewer is chosen from the family's people (a foreign key to `people.id`), never the focal person; alternatives: free-text name, no reviewer; a verified fact needs a named source in the family, and the person the memories are about should not verify their own recall material.
- A confirmed value that disagrees with a family-given date or place joins one conflict group with it; alternative: overwrite; conflicts are shown, never resolved automatically.
- Reject and unsure are logged only; alternative: delete on reject; keeps an audit trail, and the chunk rebuild already hides rejected facts.
- Consent to store and use is required on every app upload (400 otherwise); consent to outside AI services is optional and per upload; alternative: family-level consent only; matches the intake CLI's per-item questions.
- An external model is called only if the family allows it AND the upload did not say no; alternative: the upload's answer alone; either party can refuse, so the stricter one wins.

## Ask (chat)

- The model cites short ids `m1`..`mk` that the API maps back to event ids, and any id not retrieved for this question is dropped; alternative: give the model raw UUIDs; short ids are hard to invent, and validation means an answer can only cite this family's retrieved memories.
- The replay-cache key hashes the prompt version, the question, the retrieved chunk texts and the model; alternative: hash event ids; ids are random per database, chunk text is the same on a laptop and in the cloud, so recorded answers replay in the cloud.
- (Changed in Milestone 5, see [`decisions_m5.md`](../decisions_m5.md).) The public demo never calls a model and never stores messages; alternative: a key in Secret Manager; no cost or abuse risk on a public URL, and recorded answers make the demo questions look right.
- A template answer (top three memories with verified date, place and people) is the last fallback; alternative: an error; Ask always works with no key, and the template says it was made without a model.
- No model is called when no memory scores above 0.62; alternative: always ask the model; it cannot answer from nothing, and the floor was calibrated on 24 memory and 30 unrelated questions (the margin is thin: 0.630 vs 0.611).
- `CHAT_MODEL=gpt-6.1-terra`; alternative: gpt-5-mini; gpt-5-mini shuts down on December 11, 2026.
- The processor's photo description and extraction (`VLM_MODEL`, `EXTRACTION_MODEL`) also moved to `gpt-6.1-terra`, the replacement OpenAI's deprecations page lists for `gpt-5-mini-2025-08-07`; alternative: wait for M5; real ingestion would break on December 11. It has no dated snapshot (`response.model` is `gpt-6.1-terra`). It rejects reasoning effort `minimal`, so description uses `none`. The seed set's 25 descriptions and 25 extractions were re-recorded (`make warm-cache`), and the 18 Ask answers with them, because their cache key hashes chunk text that holds the model-written title, summary and scenes. One answer was recorded from inside the api-service image: its second memory scores exactly 0.62 on the host and just under in the Linux image. The new extraction also links Nonno Vito, named only in fam-russo r07's notes, so `make feature-parity` lists r07 and r01 as known differences, the same cause as fam-marsh h08. Total cost about $0.14. Calibration and the generated and real caches were not re-recorded.
- Memory text goes to the model as quoted JSON with a "data, not instructions" rule and a fixed output schema; alternative: plain text in the prompt; family notes are user text and could carry instructions.
- Answers are single-turn (earlier messages are not sent); alternative: multi-turn context; simpler, cheaper and every answer is grounded only in its own retrieval. Typed answers, no streaming (cut for time).

## Progress, scheduling and sessions

- Session scoring moved to `reminisce_common/scoring.py`, used by the evaluator and the Progress view, with a test pinning them equal; alternative: reimplement in the API; real and simulated sessions must be scored the same way.
- A practice session is a session with at least one recall attempt; alternative: every session; abandoned empty sessions would distort the report cards and the spacing counts.
- Suggested date: today, but at least 2 days after the last practice session; due memories: the coverage rule first, then predicted p below 0.6; alternatives: a fixed weekly schedule, p only; spacing and coverage are the policy's own rules, and the model adds memories that need practice. No reminders are sent (M5).
- The outcome choices follow the hints shown, so "on their own" can only be recorded at the open prompt; alternative: free choice; otherwise an attempt could claim unaided recall after a hint, which corrupts the label.
- The Session view ends the session when it closes (best effort, keepalive) and fetches no cue before Start; alternative: leave sessions open; open sessions were counted as practice and skewed spacing.
- Scheduling stays on in the public demo without storing `created_by` or `note`; alternative: 403 like uploads; the demo can show the Start-now flow without letting visitors write text.
- Progress copy says "recall support" and "practice", never a health measure; alternative: clinical terms; Reminisce makes no clinical claims.

## Backend fixes

- `life_period` uses a fixed reference date (`REF_DATE = 2026-01-01`) in training and serving; alternative: today's date; serving would drift from training once the year turned.
- The register step promotes a model only if it also beats production's validation log-loss; alternative: the AUC and calibration gate only; a model that passes the gate but is worse than production should stay a candidate.
- The gate re-scores the current production model on the run's own validation rows (`evaluate --models-root`, `production_val` in the report); alternatives: the log-loss recorded when production was registered, or promoting by hand; the recorded number came from older data, so it was not like for like.
- A voice note added to an already-processed photo is processed on its own and folded into the photo's memory; alternative: reprocess the whole photo; the photo's facts and links stay as they are, and new facts that disagree are flagged.
- The processor retries a `processing` item only after its lease (15 minutes) has run out, and claims an item under a row lock; alternative: reset every `processing` item at startup; two instances could process the same item twice.
- Photo/voice check as a relative swap test within the family: two photos are flagged when their voice notes fit each other's photos better than their own by `MEDIA_MISMATCH_MARGIN` = 0.02; alternatives: an absolute cosine threshold (0.56: 11 of 50 genuine pilot photos flagged, 148 of 200 swapped), a voice note that fits any other photo better (6 of 50 for 160 of 200), an LLM judge; the swap test flags 2 of 50 genuine photos and catches 94 of 100 pilot swaps. No absolute fallback for a family's first photo: a swap needs two photos, and the second is checked against the first.
- Names are normalised with NFKC + casefold, keeping letters of any script; alternative: ASCII only; non-Latin names became empty strings and merged different people.
- A fact that conflicts with several facts joins one conflict group with all of them; alternative: one group per pair; pairs left groups with a single member.
- The API sends a Google ID token to the private processor on Cloud Run; alternative: make the processor public; uploads need it once `PUBLIC_DEMO=false`, and the processor should stay private.
- The baseline order counts only the running session's attempts (`?session_id=` on the baseline next cue), so every session starts at memory 1; alternative: count the family's attempts; a new session could start at "Memory 5 of 8". Without a session id it still counts the family's attempts, as before.
- The suggested date is today in the caller's time zone (`?tz=`, an IANA name the browser sends); alternatives: the family's stored time zone, the date computed in the browser; no schema change, and the spacing rule still runs on the server. Without `tz` it is the UTC date, as before.
- Every route takes its database connection with `Depends(get_conn, scope="function")`, so the request's writes are committed before the response is sent; alternative: FastAPI's default `"request"` scope, which commits after the response; a client that started a session and recorded an attempt right away could get 404 for its own session (seen once in CI). `tests/test_deps.py` fails if a route uses the default.

## Acting on review decisions

- A fact taken out of use is retired (`facts.retired_at`, `retired_reason`), never deleted, and every reader filters `retired_at IS NULL`; alternatives: delete it, or move it to an archive table; the history stays auditable in the same table, and one filter per query is easy to check.
- Undo appends an `undo` review instead of editing the earlier one; alternative: delete or overwrite the decision; `fact_reviews` stays an append-only audit trail, and "latest review" keeps working for the queue and the chunk.
- Only the family member who made a decision can undo it (409 otherwise), and only the latest decision; alternative: anyone in the family; one person should not quietly reverse another's answer.
- Undoing twice is a 409, not a no-op; alternative: a silent success; the client learns its view was stale, and a double click cannot look like two undos.
- Undoing a confirmation retires the verified copy only if that confirmation made it (the copy has the review's `created_at`: both rows are written in one transaction); alternative: retire whatever `confirmed_fact_id` points at; a confirmation that matched a value the family had already given must not remove the family's own fact.
- The Review view lists recently confirmed facts (latest 20) with an Undo button, and rejected or unsure facts get one too; alternative: an Undo action on the toast; toasts disappear on a timer, which is hard to reach with a keyboard or screen reader, while a list stays put.
- Duplicate people: an unidentified person (`needs_confirmation`) can be merged into a known person of the same family; memories, facts (as source), reviews and uploads move, and the name becomes an alias; alternatives: merge any two people, or keep both and link them; known people (reviewers, the focal person) are never merged away, and the alias makes later mentions resolve to the kept person. The processor makes no person-pair suggestions, so "not the same" is the existing "Yes, we know them".
- Duplicate memories decided "same" are recorded but not merged; alternative: merge the two events; a merge would join two recall histories (the attempts and the gaps the recall model was trained on), rewrite citations in saved Ask answers, and, done by deleting one event, cascade-delete the decision itself. "Different" stays recorded and the processor never logs that pair again. M5: linking in three bands, recalibrated from these decisions.
- A "wrong photo" answer detaches the voice notes (unlink them from the memory, retire the details they gave) instead of moving them to a new pending upload; alternative: reprocess the voice note as its own memory; it changes no processor behaviour, and nothing is lost: the voice note and its facts stay stored. The model-written title and summary are not rewritten (the chunk already labels the summary unverified).
- A flag is answered once (409 after); alternative: allow flipping "wrong" back to "ok"; reattaching would also have to restore the conflict groups cleared on detach, for a case the UI does not offer.
- The photo flag is per photo, so "wrong" detaches every voice note of that photo; alternative: one flag per voice note; `media_flags` keeps one flag per photo (`UNIQUE (media_item_id, kind)`), and changing how flags are made is separate work. Most photos have one voice note.

## Synthetic data and experiments

- Three writer providers through their own SDKs' structured outputs: OpenAI `gpt-6-luna`, Anthropic `claude-haiku-5-5`, Google `gemini-3.8-flash` on Vertex AI (location `global`, billed to the Google Cloud credits); alternatives: one provider, an abstraction library (LangChain); three voices instead of one, and each module is under 50 lines two students can explain. Gemini is not served from us-east1, hence `global`.
- A provider without credentials, or one that fails a family twice, hands it to the OpenAI writer; alternative: drop the family; the plan (every fact) is the same whichever provider writes.
- Personas (five traits per uploader) change style only, never content; alternative: personas that change facts; the planner fixes every fact so the checks and the ground truth stay valid.
- Verbosity is weighted toward short notes; alternative: uniform; the pilot's descriptions are short and uneven (median about 22 words), v2's were all about 72.
- v3 is text only with placeholder media; alternative: generated photos and speech (about $150 for 300 families); the recall model and simulator never read media, and placeholders keep v3 ingestible with stub models for free.
- Families are written concurrently (`GENERATOR_CONCURRENCY`, default 8); alternative: one at a time; 300 families one at a time is slow, and one failure no longer stops the run.
- We state plainly that writer and persona text does not reach the recall model; alternative: claim the model gains from text diversity; its features come from the plan, and its gains come from ten times more simulated people. Text diversity is measured against the pilot instead.
- E3 sweeps on v3 run as parallel Vertex AI custom jobs, one per model family (`make e3-vertex`); alternative: run locally; billed to the Google Cloud credits and done in under an hour.
- When E3 has not run, selection uses E1 default settings and says so; alternative: block selection; a dry run can still be compared end to end (used before the real v3 run).
- On v3 the pre-registered rule selected an MLP (one hidden layer of 64, alpha 0.01) instead of M3's logistic regression; alternatives: keep logistic for continuity, take LightGBM (lowest log-loss, 0.6322 vs 0.6330); the rule was fixed in advance, MLP and LightGBM are within the 0.005 tie band so the simpler one wins, and logistic (0.6386) is outside it.
- The MLP is promoted through the pipeline, not by hand; alternative: register it by hand; run `reminisce-recall-20261201235735` retrained it on v3 with the same validation numbers (AUC 0.664, log-loss 0.633), beat the re-scored logistic (log-loss 0.640) and set `recall-mlp:v39` as production.
- The real v3 run used three providers and dropped the one family that failed twice instead of patching it; alternative: rewrite it by hand; the checks decide, and 299 of 300 keeps the 10× scale.
- Per-memory evaluation targets were set before the v3 results were computed; alternative: report without targets; the M1 feedback asked for targets.
- The LLM-from-history baseline and the Duolingo method check moved to M5; alternative: build them now; M4 focuses on the frontend and testing.

## Follow-up sessions (real data)

- Calls transcribed locally with faster-whisper (`large-v3-turbo`, int8 on CPU) even though OpenAI transcription was consented to; alternative: whisper-1; no audio leaves the laptop and it costs nothing.
- Draft scores by rules, then an LLM pass that sees only verified facts (only for families that allowed external models); the plan was for a person to confirm every row.
- The rows were not confirmed by a person: a blind second pass by a Claude model (which did not see the first pass's scores) plus adjudication of every disagreement against the written rubric, recorded as `scored_by: llm-crosschecked` and loaded with `--allow-unconfirmed`; alternatives: a manual review of all 50 rows, or the first pass alone; there was no team time for a manual review before the deadline, a second model catches the first one's errors (all 6 outcome disagreements were the first pass calling a transcription misspelling or a near-equivalent detail "incorrect"), and the label says honestly that no person checked them. Listed as a limitation wherever the results appear.
- Hint levels coded 0 as observed (no interviewer hints were audible), never invented; resonance left empty when the question was not asked; alternative: estimate them; inventing labels would corrupt the model check.
- Cues where the participant read their own notes are flagged `saw_notes` and every result is also reported without them; alternative: drop them; keeps the data and shows the effect.
- Latency runs from the first word of the photo's segment to the first word naming a verified fact (word timestamps); alternative: stopwatch from photo display; the interviewer did not log live, and timestamps are reproducible.
- The gap is the time since the first session (taken at 12:00 US Eastern); alternative: leave it empty as the protocol said; it is the quantity the forgetting model is about.
- Variant A (re-cue the same photos) was run, with C, D and F planned as a wave-3 A/B; alternatives: the TF's variants B–F; only A produces labels on the model's scale.

## Frontend

- No UI framework or component library: plain CSS with design tokens and our own components; alternatives: Tailwind, MUI; every line is explainable and nothing is unused.
- Mobile first: a header plus bottom tab bar under 1000px, a side navigation above; alternative: desktop first; family members mostly use phones.
- A Family / Sessions role switch decides which tabs show; it is a view, not a login; alternative: separate apps; auth comes in M5.
- Native controls where they are familiar: `<select>` for the family, radios for choices, `<dialog>` for sheets; alternative: custom widgets; free accessibility (focus trap, Escape, keyboard).
- Fonts bundled with Fontsource (Newsreader, Atkinson Hyperlegible Next); alternative: Google Fonts; no third-party requests.
- Role, tab and family remembered in `localStorage`; alternative: URL routing; small and enough without accounts.
- Installable (manifest, icons) but no service worker; alternative: offline mode; offline sync needs auth and conflict handling first.
- Upload status polling stops after 3 minutes (`POLL_LIMIT_MS`) with a calm "taking longer than usual" note and a Check again link; alternative: poll forever; a stuck processor kept the page polling every 1.5 s with no end.

## Tests, CI and CD

- Browser tests live in `src/frontend/e2e/`, not a top-level `tests/e2e/`; alternative: a second `package.json`; Node resolves `@playwright/test` from the test file's folder upward.
- Browser tests run with reduced motion and wait for animations before axe; alternative: retry flaky runs; axe measured colour contrast mid-fade and failed at random.
- Tests select by role and label, never CSS class; alternative: test ids; a restyle cannot break them and missing labels fail.
- Coverage gate 50% per Python service in CI (`--cov-fail-under=50`), with 70% reported as the M5 target; alternative: one total; the spec's threshold, per service so no service hides behind another.
- CD is a separate `cd.yml` triggered by `workflow_run` on CI success for `milestone4` (plus manual dispatch); alternative: a deploy job inside `ci.yml`; deploys only after every test passed, with its own minimal permissions. Because `workflow_run` runs from the default branch, the default branch is `milestone4` (and moves to `main` in M5).
- Workload Identity Federation instead of a key file, with the provider accepting only this repository's and owner's numeric ids, the deploy branch and `cd.yml`; alternative: a service-account key in GitHub secrets; no long-lived key, and no other workflow, branch or pull request can deploy.
- CD runs build, migrate, services and a smoke test only, never `all`; alternative: the full `make deploy`; uploading data needs local DVC data and re-ingesting is not a code deploy.
- Deploy refuses a dirty working tree unless `ALLOW_DIRTY=1`; alternative: tag anyway; an image tag must name the code it contains.
