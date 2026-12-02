# Pilot follow-up session (2 to 3 weeks after the first session)

The first pilot session (November 2026) recorded each person's 5 memories once: a written
description and a voice recording. That is a baseline, not recall data. Nothing in it says
how well a memory comes back later, which is what the recall model predicts.

This second session turns the baseline into recall data. Each person sees their own photos
again, without the text, and we record how much comes back unaided and how many hints it
takes. Every cue becomes one `recall_attempts` row, the same table the simulator writes for
synthetic patients. That gives the recall model its first real rows to be checked against.

These are healthy adults remembering their own recent photos, so most memories will come back
unaided. That is expected and fine: the pilot checks that the protocol and logging work, and
gives a real reference point for the simulator. It is a sanity check, not evidence about the
model, and it says nothing about anyone's health.

## When and who

- 14 to 21 days after the person's first session. Write down the exact date of both sessions.
- Same 10 people, one at a time, about 15 minutes each. In person or on a video call.
- The interviewer runs the app; the participant only looks at the photo and talks.
- Do not tell the participant in advance that we will ask about the same memories, and do
  not let them reread their descriptions before the session.

## Setup (interviewer)

1. Run the app with the pilot data locally (`make run`; real data never goes to the cloud).
2. Open the participant's family (`pilot-01` … `pilot-10`) and the Session tab.
3. Start a session (`POST /families/{id}/sessions`, `kind: "baseline"`). The baseline policy
   uses a fixed, seeded order, so every participant gets a reproducible order.
4. Have a timer ready (the app shows one; a phone stopwatch also works).

## Per memory: the 4-level hint ladder

The app builds a ladder from that memory's **verified facts only**, which in the pilot are
the participant's own written description, place, people and date:

| Level | What the interviewer shows or says | Example shape |
|---|---|---|
| 0 | The photo only, with the open prompt | "Take a look at this photo. What comes to mind?" |
| 1 | Where | "This was at …" |
| 2 | Who | "You were there with …" |
| 3 | When, plus one detail (a near-answer) | "It was … . …" |

Steps for each memory:

1. Show the photo at level 0 and start the timer when the photo appears.
2. Let the person talk. Stop the timer at the first specific fact (a place, a person, a
   time, or an event detail). That time is `response_latency_ms`.
3. Decide whether the person has **recalled** the memory: they state at least **two** of the
   four key facts (where, who, when, what happened) and none of them contradicts their
   written description.
4. If not, go up one level and repeat step 3. Stop at level 3.
5. Log the attempt (one row):

| Field | How to set it |
|---|---|
| `hint_level` | The level at which the person recalled it, or 3 if they did not |
| `outcome` | `unaided` (recalled at level 0), `hinted` (recalled at 1 to 3), `missed` (nothing specific even at level 3), `incorrect` (a key fact confidently stated that contradicts the description) |
| `resonance` | Ask "How strongly did that one come back?": a lot = `high`, some = `medium`, a little = `low` |
| `response_latency_ms` | From step 2. Leave empty if they never gave a specific fact |

Use the app's attempt buttons, or `POST /families/{id}/sessions/{session_id}/attempts`. End
the session with `POST …/end` (`stop_reason: "completed"`).

## Rules for the interviewer

- Read hints exactly as the app shows them. Do not add your own words or confirm guesses.
- Do not correct the person during the session. Disagreements with the description are
  logged as `incorrect`, not argued.
- Keep it light. If the person wants to stop, stop, and end the session with
  `stop_reason: "participant_stopped"`.
- Recording is allowed only with the participant's consent, asked before the call starts, to
  both the recording and its transcription. The November 2026 calls were recorded on Zoom with
  every participant's consent. The audio (and any video or chat file) stays on the team
  laptop: it is never committed to git, uploaded to the bucket, or deployed. Transcripts and
  draft scores live in a folder outside the repository. Only the scored rows go to DVC.
- From a recording, attempts are scored afterwards with `followup.py` (see
  `src/data-collector/README.md`): local transcription, a draft score per memory, and a person
  who confirms every row before it is loaded. (Wave 2 had no human review: a blind second
  model and rubric adjudication instead; see `followup_results.md`.)

## Interviewer script

> "Thanks for doing this again. I'll show you some photos, one at a time. For each one, just
> tell me whatever comes to mind: where it was, who was there, when, what happened. There are
> no right or wrong answers, and it's not a test of you. It's a test of our app. If nothing
> comes to mind, that's completely fine. I may give you a small hint, and then we move on.
> You can stop at any point. Ready?"

For each photo:

> "Here's the next one. What comes to mind?"
>
> (If needed, read the app's hint) "Here's a hint: …"
>
> (After recall or level 3) "How strongly did that one come back: a lot, some, or a little?"

At the end:

> "That's all five. Thank you. Your answers are saved under a code, not your name, and you can
> ask us to delete them at any time."

## After the session

- `days_since_last_attempt` is set to the gap since the first session (the last time the
  person deliberately went over the memory), not left empty. The November 2026 pilot did this;
  [`followup_results.md`](followup_results.md) explains the choice.
- The scored rows are written to `data/raw/real/followup/attempts.parquet` + `manifest.json`
  (`followup.py load`), versioned with DVC like the rest of the real data. The same command
  with `--to-db` writes them to a running database as real `sessions` and `recall_attempts`.
- Report aggregates only: unaided rate, mean hint level, resonance shares. Never quotes.

## What this data is used for

- A real check on the simulator: are unaided rates and hint curves after 2 to 3 weeks in a
  plausible range for healthy adults?
- A first real test set for the recall model, kept apart from training. With 50 rows it can
  only show gross miscalibration, not prove the model is good.
- A repeat at 6 to 8 weeks would give a second point per memory, so the forgetting rate
  itself can be estimated.
