# Pilot follow-up (wave 2): method and results

> **Status: model-scored with a cross-check, not human-reviewed.** The plan was for a team
> member to confirm all 50 rows. There was no team time for that before the deadline, so the
> rows were scored by two independent models and the disagreements were adjudicated against
> the written rubric (see [Scoring and cross-check](#scoring-and-cross-check)). No person
> confirmed any row. The data says so (`scored_by: llm-crosschecked`), and the rows were
> loaded with `followup.py load --allow-unconfirmed`. Treat every number below as
> model-scored.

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
| Cross-check | A blind second pass by a Claude model that did not see the first pass's scores; disagreements adjudicated against the rubric (`scored_by: llm-crosschecked`). Planned as a human review of every row; not done (see the status note) | review sheet outside the repo |
| Loading | Cross-checked rows, loaded with `--allow-unconfirmed` → `data/raw/real/followup/attempts.parquet` + `manifest.json` (DVC), and real `sessions` + `recall_attempts` rows for the pilot families | `followup.py load [--to-db]` |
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

### Scoring and cross-check

No person reviewed the rows. Instead:

1. **First pass**: the OpenAI model above, which saw only the participant's verified facts
   and the transcript excerpt for each photo.
2. **Second pass, blind**: a Claude model scored the same 50 excerpts against the same
   rubric without seeing the first pass's scores.
3. **Adjudication against the rubric** where the two passes differed:
   - 23 of 50 rows agreed fully.
   - 6 rows differed on the outcome. In all 6 the first pass called a cue `incorrect`
     because of a speech-to-text misspelling of a name (a similar-sounding first name) or a
     near-equivalent detail (for example "regional round" vs "first round", or a
     neighbouring town). The rubric counts only a confidently wrong key fact as a
     contradiction, so all 6 became `unaided`.
   - 19 rows differed on the count of verified facts recalled; the lower count was kept.
   - In one participant's call, photos 3 and 5 were talked about in the other order, so
     those two excerpts were re-paired with the right memories before scoring.

This is a consistency check between two models, not a human judgement. Both passes read the
same automatic transcript, so a transcription error that misleads both is not caught.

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
| Interviewer logs each attempt live in the app | Scored afterwards from the transcript by two models with rubric adjudication; not confirmed by a person |
| Interviewer shows a photo, then reads the app's hints | Found by both scoring passes (not checked by a person): in all 10 recordings the participant talks through the 5 photos in order ("the first picture …", "next …") and no interviewer speech, hint or "how strongly" question is audible (the interviewer was muted or silent). So **hints were not read from the app**: every hint level is 0 as observed (never invented), and resonance is left empty |
| The participant sees only the photo | In a few memories the participant reads out their own earlier description or date ("according to the description"). Those cues are flagged `saw_notes`, and every recall number is also reported without them |
| Latency by stopwatch from the photo appearing | From the participant's own transition to the photo (first word of its segment) to the first word naming a verified fact, from word timestamps |

## Results

From `scripts/followup_eval.py` on the cross-checked rows
([`docs/examples/followup_eval.json`](../examples/followup_eval.json)). Aggregates only.
Model-scored, not human-reviewed (see the status note).

### Recall summary (n = 50 cues, 10 participants)

| Metric | All 50 cues | 47 cues where the notes were not seen |
|---|---|---|
| Unaided rate | 1.0 (50 / 50) | 1.0 (47 / 47) |
| Outcome shares (unaided / hinted / missed / incorrect) | 1.0 / 0 / 0 / 0 | 1.0 / 0 / 0 / 0 |
| Mean hint level | 0 (as observed: no hints were read) | 0 |
| Resonance shares (high / medium / low / not asked) | 0 / 0 / 0 / 1.0 (never asked) | same |
| Median response latency | 4.6 s | 4.5 s |
| Gap since first session | 18.4–20.5 days | 18.4–20.5 days |

Every cue was recalled unaided. These are healthy young adults recalling recent memories
after three weeks: they are at the ceiling, and a single outcome class carries little
information. Nothing here is a clinical or diagnostic statement.

### Model check (sanity check only: n = 50, healthy adults)

The production recall model (the M3 logistic model, which `models/release/recall` held when this wave was scored; it now holds the MLP, version
`logistic-sim-61252b2a-da44f9-2510ksjy`) predicts p(unaided) for each real cue from the same
`build_features` used in training and serving. Each cue is the memory's first cue in the app,
so the history features are zero; the release model does not use the gap.

| Metric | All 50 cues | 47 cues, notes not seen |
|---|---|---|
| Mean predicted p vs observed unaided rate | 0.512 vs 1.0 | 0.512 vs 1.0 |
| Brier score (a constant at the observed rate scores 0.0) | 0.238 | 0.239 |
| Log-loss | 0.670 | 0.670 |
| AUC | not computed: only one outcome class | not computed |

Calibration table (equal-width bins): all 50 predictions fall in the 0.4–0.6 bin (mean
p 0.512, observed 1.0). The model, trained only on simulated people, under-predicts this
group's recall by about half. That is a calibration gap for this population, not a finding
about the model in general: n = 50 with one outcome class is a sanity check, not an
evaluation.

### Simulator check

The simulator's `healthy_baseline` profile (15 families, 2,480 cues), each memory cued once
after an 18–21 day gap (5 seeds), against the real unaided rate.

| | Unaided rate |
|---|---|
| Simulated healthy baseline, all memories | 0.44 |
| Simulated healthy baseline, memories from the last 10 years (180 cues) | 0.483 |
| Real pilot (wave 2) | 1.0 |

The simulator under-predicts too, by a similar margin to the model. Both were built for a
population with lower recall than healthy young adults on recent memories; calibrating them
on real data is a Milestone 5 item.

### Evolve and connect (per memory, n = 50)

| Metric | Mean | Median | Range |
|---|---|---|---|
| Verified facts per memory | 4.72 | 4 | 2–10 |
| Verified facts recalled | 3.08 | 3 | 1–7 |
| Verified facts dropped | 1.64 | 1 | 0–7 |
| Share of verified facts recalled | 0.67 | 0.71 | 0.12–1.0 |
| New details per memory | 6.9 | 7 | 2–17 |
| Links to other memories | 0 | 0 | 0–0 |

- 82 % of memories had at least one verified fact dropped; every memory (100 %) had at least
  one new detail not in the written description. No one linked a memory to another of their
  memories.
- Share of verified facts recalled by the order the photo was shown: 1st 0.687, 2nd 0.629,
  3rd 0.693, 4th 0.677, 5th 0.648 (no trend; unaided rate 1.0 at every position).

Fact-level recall (about two thirds of the verified facts come back) is the more informative
signal here, because the cue-level outcome is at the ceiling. New details are stored as
unverified `transcript` facts and never become verified facts.

## Limits

- 10 healthy adults and 50 cues: enough to check the protocol, the logging and gross
  miscalibration, not to evaluate the model. Nothing here says anything about anyone's health.
- Recent memories (most from the last year) after 3 weeks are near the ceiling for unaided
  recall; the detail counts are where change shows in this group.
- Segment boundaries, hints and detail counts come from a transcript without speaker labels.
- **No person reviewed the scores.** They come from two models and a rubric adjudication
  (`scored_by: llm-crosschecked`). The cross-check catches disagreements between the models,
  not errors both share (for example a transcription error both read the same way). Detail
  counts are the least certain: the passes differed on 19 of 50 rows, and the lower count was
  kept.
- One outcome class (every cue unaided): no AUC, and the Brier score and log-loss only measure
  how far the predictions are from 1.0.
