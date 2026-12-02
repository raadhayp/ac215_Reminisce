# Pilot follow-up (wave 2): method and results

> **Status: draft scores only.** Every number below marked _pending human review_ is filled
> in after a team member has confirmed all 50 rows of the review sheet. Until then the
> tables show placeholders, never machine scores presented as results.

Ten pilot participants (`pilot-01` … `pilot-10`, healthy adults) saw their own 5 photos again
18–21 days after their first session. Each photo shown becomes one real `recall_attempts`
row. Why this protocol and not another one is in
[`followup_protocol_variants.md`](followup_protocol_variants.md); the written session plan is
[`followup_session.md`](followup_session.md).

**Consent.** All 10 participants consented to the follow-up call being recorded and to its
transcription by OpenAI (confirmed by the team member who ran the calls, 2026-12-01; the
record is kept with the private review files).

## Method

| Step | What we did | Where |
|---|---|---|
| Calls | 10 Zoom calls, Nov 28–30 2026, 3–13 min each (58 min in total) | recordings stay on the team laptop |
| Transcription | **Local** speech-to-text (faster-whisper 1.2.1, `large-v3-turbo`, int8 on CPU) with word timestamps. No audio left the laptop, although OpenAI transcription was consented to | `followup.py transcribe` |
| Segmenting | Each call cut into its 5 memories at the photo transitions; each segment matched to one of the participant's memories by which memory's verified facts (place, people, date, description words) it mentions | `followup.py draft` |
| Draft scores | Rule-based draft (`scored_by: rules`), then an OpenAI pass (`gpt-5.4-mini-2026-03-17`, Structured Outputs, `scored_by: llm`) that sees one call's transcript and that participant's **verified facts only**, and only for families with `allow_external_models: true`. Two runs cost $0.19 in total (cost estimate printed first; cap $3) | `followup_score.py`, `followup_llm.py` |
| Human review | A team member checks every row in a private review sheet and corrects it (`scored_by: human`) | review sheet outside the repo |
| Loading | Confirmed rows → `data/raw/real/followup/attempts.parquet` + `manifest.json` (DVC), and real `sessions` + `recall_attempts` rows for the pilot families | `followup.py load [--to-db]` |
| Analysis | Aggregates only | `scripts/followup_eval.py` |

**Scoring rubric** (unchanged from the protocol): a memory is *recalled* when the person
states at least 2 of where / who / when / what happened, and none contradicts their own written
description (1 is enough when only one of the four was recorded). `unaided` = recalled before
any hint; `hinted` = after 1–3 hints; `missed` = not recalled; `incorrect` = a key fact stated
confidently and wrong. `resonance` comes only from an answer to "how strongly did that come
back"; it is left empty when the question was not asked. `response_latency_ms` runs from the
start of the photo's segment to the first specific fact, from word timestamps.

**Per-memory "evolve and connect" counts.** Each memory's verified facts are split into
atomic facts (date, place, each person, each event detail of the description). We count how
many came back (recalled), how many did not (dropped), the specific details mentioned that are
not in the description (new details), and how many of the person's other memories they
brought up (links). New details are stored as unverified facts with source `transcript`; they
never become verified facts.

### Timing choices

- **Session time.** Zoom writes the recording file when the call ends; the session starts at
  (file time − recording length). Each attempt's `created_at` is the session start plus the
  moment its photo's segment starts, because the recall-model features use `created_at`.
- **Gap.** `days_since_last_attempt` is set to the time since the first session (description
  and recording, the last time the person deliberately went over the memory). The protocol
  leaves it empty on a memory's first logged attempt; we record the gap because it is the
  quantity the forgetting model is about. Only the date of the first session is known, so its
  time is taken as 12:00 US Eastern (±12 h on an 18–21 day gap).

### Deviations from the written protocol

| Protocol | What happened |
|---|---|
| Do not record audio | Recorded with consent (above); audio, video and chat files never leave the laptop and are never versioned |
| Interviewer logs each attempt live in the app | Scored afterwards from the transcript, then confirmed by a person |
| Interviewer shows a photo, then reads the app's hints | Draft finding, confirmed row by row in the review: in all 10 recordings the participant talks through the 5 photos in order ("the first picture …", "next …") and no interviewer speech, hint or "how strongly" question is audible (the interviewer was muted or silent). So **hints were not read from the app**: every hint level is 0 as observed (never invented), and resonance is left empty |
| The participant sees only the photo | In a few memories the participant reads out their own earlier description or date ("according to the description"). Those cues are flagged `saw_notes`, and every recall number is also reported without them |
| Latency by stopwatch from the photo appearing | From the participant's own transition to the photo (first word of its segment) to the first word naming a verified fact, from word timestamps |

## Results

_Pending human review._ Filled from `scripts/followup_eval.py` on the confirmed rows
(`docs/examples/followup_eval.json`).

### Recall summary (n = 50 cues, 10 participants)

| Metric | Value |
|---|---|
| Unaided rate | _pending human review_ |
| Outcome shares (unaided / hinted / missed / incorrect) | _pending_ |
| Mean hint level | _pending_ |
| Resonance shares (high / medium / low / not asked) | _pending_ |
| Median response latency | _pending_ |
| Gap since first session | 18–21 days |

### Model check (sanity check only: n = 50, healthy adults)

The production recall model (`models/release/recall`) predicts p(unaided) for each real cue
from the same `build_features` used in training and serving. Each cue is the memory's first
cue in the app, so the history features are zero; the release model does not use the gap.

| Metric | Value |
|---|---|
| Mean predicted p vs observed unaided rate | _pending_ |
| Brier score (vs a constant at the observed rate) | _pending_ |
| Log-loss | _pending_ |
| AUC | computed only if both classes have ≥ 5 rows |

Calibration table (equal-width bins): _pending_. The same metrics are also reported on the
cues where the participant could not read their notes (`model_check_notes_not_seen`).

### Simulator check

The simulator's `healthy_baseline` profile, each memory cued once after an 18–21 day gap
(5 seeds), against the real unaided rate.

| | Unaided rate |
|---|---|
| Simulated healthy baseline, all memories | _pending_ |
| Simulated healthy baseline, memories from the last 10 years | _pending_ |
| Real pilot (wave 2) | _pending_ |

### Evolve and connect (per memory)

| Metric | Mean | Median | Range |
|---|---|---|---|
| Verified facts per memory | _pending_ | | |
| Verified facts recalled | _pending_ | | |
| Verified facts dropped | _pending_ | | |
| Share of verified facts recalled | _pending_ | | |
| New details per memory | _pending_ | | |
| Links to other memories | _pending_ | | |

## Limits

- 10 healthy adults and 50 cues: enough to check the protocol, the logging and gross
  miscalibration, not to evaluate the model. Nothing here says anything about anyone's health.
- Recent memories (most from the last year) after 3 weeks are near the ceiling for unaided
  recall; the detail counts are where change shows in this group.
- Segment boundaries, hints and detail counts come from a transcript without speaker labels.
  That is why every row is checked by a person before it is used.
