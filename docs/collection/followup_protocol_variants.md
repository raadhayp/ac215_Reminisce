# Follow-up protocol: the variant we ran, the ones we did not, and the wave-3 A/B test

The pilot's first session (Nov 9–11, 2026) recorded each participant's 5 memories once: a
written description, place, people, date and a voice recording. A second session was needed to
turn that baseline into recall data. On 11/20 our TF pointed out that there are several
reasonable ways to run a follow-up, that we could not know the right one in advance, and that
what counts for the course is a protocol we can justify, with a plan to compare variants. This
document is that justification. The session itself is specified in
[`followup_session.md`](followup_session.md); the results are in
[`followup_results.md`](followup_results.md).

## What the follow-up has to measure

The recall model predicts one thing: the probability that a person recalls a memory **unaided**
when its photo is shown again, after some gap (`reminisce_common/features.py`; label
`y = 1` if the outcome is `unaided`). The adaptive session uses that probability to choose the
next photo and the starting hint level. So the follow-up must produce, for each memory:

1. an outcome on the same scale the app logs (`unaided`, `hinted`, `missed`, `incorrect`),
2. the hint level reached on the app's 4-level ladder,
3. the real gap since the memory was last reviewed, and
4. enough detail to see *how* a memory fades in healthy adults. Our TF's point on 11/20 was
   that healthy people rarely lose a whole memory after a few weeks; what changes is which
   details come back. We therefore also count, per memory, the verified details recalled and
   dropped, the new details added, and links to the person's other memories ("evolve and
   connect").

## The five variants

| # | Variant | What the participant is asked | What it measures | Pros | Cons |
|---|---|---|---|---|---|
| A | **Re-cue the same photos (ours)** | Each of their 5 photos again, no text; open prompt, then the app's hints only if needed; "how strongly did it come back?" | Unaided recall, hints needed, response time, resonance, details kept / dropped / added, after a known gap | Same cue as the app and the simulator, so every answer is one `recall_attempts` row the model can be checked against; the gap is known; cheap (one short call) | The second showing is itself a review, so wave 3 measures forgetting after a refresh, not from the original event; healthy adults near the ceiling on unaided recall |
| B | **Skip the old memories, collect new ones** | Five new photos and descriptions; nothing old is shown | Collection rate, how memory descriptions vary across people and time | More memories for the graph and for synthetic-vs-real comparison; no practice effect | Produces no recall outcome at all, so nothing for the recall model; it is a second intake, not a follow-up |
| C | **Review the previous summary and reinforce** | The participant reads or hears the stored description, then retells it | Retention after an explicit study step; whether reinforcement changes the next recall | Closest to a "spaced review" product; tests that the stored summary is right | The retelling right after reading is not recall (the answer was just shown); outcome is close to 100% by construction and cannot label the model |
| D | **Revisit and probe different aspects** | The same photo, then targeted questions about parts not in the description (who took it, what happened next, what was eaten) | Breadth of the memory beyond the first telling; how a memory "evolves" | Gives new details for the graph; shows the memory is richer than its description | No ground truth for the new aspects (they cannot be scored right or wrong); questions are interviewer-dependent and hard to standardize |
| E | **A tangential, related memory** | A prompt built from one memory's people or place ("another time you were with …") | Whether one memory cues another; graph links | Tests the graph's "connectivity" idea directly | Outcome is open-ended; the related memory is unknown to us, so it cannot be verified; not one of the photos the model scores |
| F | **Fact questions** | Short factual questions from the verified facts ("who was with you at …?", "when was this?") | Recall of specific facts, independent of the photo | Fast, objective, easy to score | Measures fact retrieval, not reminiscence; the question gives away part of the answer; not how the app cues |

(B–F are the variants our TF listed on 11/20, in his words "skip the old memory and go on to
new ones", "review a previous summary and reinforce it", "review a previous memory and probe
different aspects", "a tangential memory", and "fact-based questions, e.g. who are some people
in your family". A is what our protocol already specified.)

## Why we ran A

- **It produces labels.** Only A gives an outcome on the scale the model is trained and served
  on. B, D and E produce no outcome; C's outcome is trivially "recalled"; F's outcome is on a
  different scale (per-fact, after a leading question).
- **It is the product's own interaction.** The app's session shows a photo, waits, then reads
  the hint ladder. Running the follow-up the same way means the real rows sit in the same
  `sessions`/`recall_attempts` tables as the simulator's and can be compared directly with the
  simulated healthy-baseline profile.
- **It already contains the useful parts of D and F.** The hint ladder's levels are fact cues
  (where, who, when + detail), so a memory that needs hints shows *which* fact unlocked it,
  which is F's signal without asking F's leading questions first. And counting details kept,
  dropped and added per memory captures D's "how the memory evolves" without unscripted probes.
- **One variant per person keeps the pilot interpretable.** With 10 people, splitting them
  across variants would leave 2 per arm, which says nothing. A pilot's job is to check that one
  protocol works end to end; comparing variants is the next wave's job (below).

The cost of choosing A is that its main outcome is near the ceiling for healthy adults after
2–3 weeks. That is expected, and it is why the per-memory detail counts were added: they are
where forgetting shows up in this population.

## Deviations from the written protocol

| Written protocol | What happened | Effect |
|---|---|---|
| "Do not record audio in the follow-up" | The calls were recorded on Zoom with every participant's consent (to recording and to OpenAI transcription) | Allowed scoring from the recording instead of live; the rule in `followup_session.md` is updated. Audio stays on the team laptop: never in git, the bucket or the cloud |
| The interviewer logs each attempt in the app | Scored afterwards from a local transcript (draft scores by rules and an LLM, then a blind second-model pass with rubric adjudication; no human review, see `followup_results.md`) | Response latency comes from word timestamps, so it is measured from the photo prompt, not a stopwatch |
| Hints read exactly as the app shows them, then "how strongly did it come back?" | No interviewer hint or resonance question is audible in any of the 10 recordings: each participant talked through their 5 photos in order (found by both scoring passes, not checked by a person) | In practice wave 2 ran A's free-recall step only (level 0 for every photo), which already measures what the model predicts (unaided recall). Hint levels are coded 0 as observed, never invented; resonance is empty |
| The participant sees only the photo | A few memories show the participant reading their own earlier description or date | Flagged per memory (`saw_notes`); results are also reported without those cues |

For wave 3 the interviewer runs the app's session screen (photo only, hints from the app,
the resonance question), so the hint ladder and resonance are actually exercised.

## Wave 3 (6–8 weeks after the first session, January 2027): an A/B design

**Question.** Does the way a follow-up is run change (1) the next recall of the same memory and
(2) how much new, linkable detail we collect?

**Arms** (each participant's 5 memories are split across arms, so every person sees every arm
and person-level differences cancel out):

| Arm | Per memory | Primary outcome |
|---|---|---|
| A (control) | Re-cue the photo, hint ladder, resonance | unaided recall at the next wave |
| C | Show the stored description for 30 s first, then re-cue as in A one minute later | unaided recall at the *following* wave (wave 4), vs A |
| D | Re-cue as in A, then two scripted probe questions from a fixed list | new details per memory; unaided recall at wave 4 |
| F | Three fact questions from the verified facts, no photo | per-fact accuracy; agreement with A's hint level for the same person |

B (new memories) and E (tangential memory) are run for everyone at the end of the call, outside
the comparison, because they add data rather than test an intervention: each participant adds 2
new photos (B), and is asked once for a memory related to the one they recalled best (E). New
memories enter the graph as usual; tangential memories are logged as candidate links for the
family to confirm.

**Assignment.** Memories are randomized to arms within each person with a fixed seed (a Latin
square over 5 memories and 4 arms: one arm gets 2 memories, rotated across people). The
interviewer reads only scripted text; the app shows the hints.

**Sample size, honestly.** 10 people × 5 memories gives 50 memory-observations per wave, about
12 per arm. That is enough to see a large difference in new-detail counts (D vs A), not a
small difference in unaided rate near the ceiling. Wave 3 is therefore a feasibility test of
the A/B machinery; a confirmatory comparison needs more participants (the recruiting post asks
for more contributors through the course forum).

**Analysis plan (written before the data).** Primary: mixed-effects logistic regression of
unaided recall on arm, with a random intercept per person, at the wave after the intervention.
Secondary: Poisson regression of new-detail counts on arm. Report effect sizes with intervals,
not only p-values, and the per-memory detail counts for every arm.

**What the recall model gets.** Arms A and D produce `recall_attempts` rows as now. Arm C rows
are flagged as "after a study step" (a review, so the gap resets). Arm F rows are kept in a
separate table: they are not on the photo-cue scale and are never used as model labels.

## What this protocol is not

The participants are healthy adults. Nothing here measures or claims anything about anyone's
health; the follow-up checks that our logging works and gives the simulator a real reference
point.
