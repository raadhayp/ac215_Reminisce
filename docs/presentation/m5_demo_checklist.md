# Milestone 5 demo checklist (recording day)

The shot list for [`m5_video_script.md`](m5_video_script.md). Follow it top to bottom. The demo
runs **locally** (`http://localhost:3001`), in mock mode, on the **Okafor family**, a synthetic
sample family that has one model guess to confirm, one disagreement (1992 vs 1993) and no
practice sessions yet. Every label below is copied from `src/frontend/src`.

## 1. Pre-flight (15 minutes before recording)

### The app

1. From the repo root: `FRONTEND_PORT=3001 make run`. Wait until `docker compose ps` shows the
   frontend, api-service and recall-service running (healthy where a health check exists).
2. Check the demo state from a terminal (read-only calls):

   ```bash
   # the jollof guess is still waiting for review (if not, see "Reset" below)
   curl -s localhost:3001/api/families/fam-okafor/review | grep -o 'Afterward, the family celebrated with jollof rice at home.'
   # the recall model is up: expect "model_available":true and mlp-sim-8567dcad-4da811-kn9ivuvw
   curl -s localhost:3001/api/families/fam-okafor/schedule/suggested | grep -o '"model_available":[a-z]*,"model_version":"[^"]*"'
   ```

3. In the browser, **off camera**: open `http://localhost:3001`, choose **The Okafor family** in
   the family picker (header, under *Sample families*), click **Family** in the role switch,
   then the **Memories** tab. Reload: it must reopen on Okafor / Memories (the choice is kept in
   the browser). **Do not open the family picker on camera**: locally it also lists the ten
   pilot families and the team pilot, which are real people's data.
4. Do **not** ask, confirm or run a session on Okafor before recording. Ask's recorded answer
   is keyed on the memory's chunk text: once the jollof detail is confirmed, the same question
   gets a plain template list instead of the "1992 or 1993" answer. Order matters: Ask (4.2)
   comes before Review (4.3).

### Reset before recording

Test runs (`make test-e2e`, `make test-system`) and rehearsals write into the running stack:
"Test picnic" memories with coloured-square photos and *E2E Tester* / *System Test* waiting for
confirmation in Russo, rehearsal confirmations and Ask messages in Okafor, test accounts. Clear
them once, with the stack from step 1 running, from the repo root:

```bash
make demo-reset              # dry run: lists what it would delete, changes nothing
make demo-reset CONFIRM=1    # apply (under a minute), then reload the browser
```

It deletes the three sample families (Okafor, Russo, Marsh) and re-ingests them from
`data/synthetic` with the recorded model outputs (no API key), so they are exactly as after a fresh
`make run`. It also deletes test accounts (`secprobe-*` and `@example.org/.com/.net` e-mails) and
an empty public *Probe* family. Pilot, team and private families are never touched. The delete
is one transaction; if anything does not fit these rules (for example an upload still processing
in another family) it stops with an error and changes nothing. `FAMILY=fam-okafor` limits it
to one sample family. Afterwards run the two pre-flight `curl` checks again. The footer then
shows the data version and counts of this seed-only ingest.

### The screen

- 1920×1080, browser zoom 110%, OS in light mode, bookmarks bar hidden, notifications off
  (Do Not Disturb), one browser window, no other tabs.
- Terminal for the scaling log: large font (20 pt+), dark theme, `docs/examples/k8s_scaling.log`
  open in `less` at the top.
- Editor with `src/deployment/pulumi/workloads.py` open, large font.

### Assets to have ready (export before recording)

| For | Asset |
|---|---|
| 1, 0:00 | Raadhay's move-in-day photo (his own; any personal photo works) |
| 1, 0:15 | title card "Reminisce: a memory companion" |
| 2 | constraints slide: three rows *Constraint → Decision* (text in the script) |
| 3 | the architecture figure: [`figures/architecture.png`](../figures/architecture.png) (1920 px; open [`figures/architecture.svg`](../figures/architecture.svg) in a browser for sharp zooms) |
| 3, deployment | zones ② and ⑥ of [`figures/architecture.png`](../figures/architecture.png), [`examples/k8s_scaling.log`](../examples/k8s_scaling.log), [`screenshots/m5_cd_run.png`](../screenshots/m5_cd_run.png), and <https://34-117-222-47.sslip.io> open in a tab |
| 5 | evaluation slide (three rows), challenge slide (two columns), [`examples/figures/trajectory.png`](../examples/figures/trajectory.png) |
| 6 | end card: "Reminisce · Raadhay Patel and Zani Xu · github.com/raadhayp/ac215_Reminisce" with [`screenshots/m5_qr.png`](../screenshots/m5_qr.png) |

## 2. Shot list: the demo (script part 4, 3:08–4:58)

Record as one continuous take. Speak the script lines over it, or record silent and narrate
afterwards. Expected text on screen is in *italics*.

| # | Time | Click path | What must be visible |
|---|---|---|---|
| 4.1 | 3:08 | Already on **Family → Memories**. Click the card **Mom Becomes a Citizen**. | A sheet with *Family members disagree*: *Relatives remember the **when** differently…* **1992** — Emeka Okafor, **1993** — Ada Bell; *Verified · what the family told us*; *Unverified · model suggestions, never used as fact* (three details, including the jollof rice one) |
| 4.2 | 3:24 | Close the sheet. **Ask** tab. Click in *Your question*, type `When did Mom become a citizen?`, press Enter. Then type `What kind of car did Grandpa drive in Lagos?`, press Enter. | First answer: badge *From your family's memories*, text "Family members remember the year differently: some say … 1992, while others say 1993…", *Memories used*: **Mom Becomes a Citizen**, fine print *A recorded answer from gpt-6.1-terra, replayed.* Second: badge *No memory found*, "I don't have a memory about that yet.", fine print *No memory matched closely enough, so no AI model was asked.* |
| 4.3 | 3:39 | **Review** tab. *Who is reviewing?* → **Ada Bell (daughter)**. Under *Details the models suggested*, find the card **Mom Becomes a Citizen** with *The AI read this into the notes:* **Afterward, the family celebrated with jollof rice at home.** (not the "big pot of jollof rice" one). Click **Confirm**. Scroll to the bottom. | Toast *Confirmed. It is now a verified fact. You can undo it under "Recently confirmed".* Section *Recently confirmed*: *Detail: **Afterward, the family celebrated with jollof rice at home.** — confirmed by Ada Bell* and an **Undo** button. On the way down, *Where the family remembers differently* shows 1992 / 1993 again |
| 4.4 | 3:59 | **Search** tab. Type `the day she became a citizen` (it is also the box's placeholder), click **Search**. On result 1, **Mom Becomes a Citizen**, open **Retrieved chunk text**. | Under *Verified facts:* the line `- detail: Afterward, the family celebrated with jollof rice at home.`; further down `Summary (model-written, unverified): …` |
| 4.5 | 4:12 | Role switch → **Sessions** (opens the **Session** tab). *Session type* → **Adaptive**. Click **Start a session**. On the cue: click **Show the next hint** once → **Remembered with a hint** → *How much did it resonate?* **High** → **Save and continue**. Next cue: **Remembered on their own** → **Medium** → **Save and continue**. Click **End session**. | Banner *Hints are built only from verified family facts. **Adaptive**: The recall model picks the memory to cue next.* On each cue: *Memory 1 of …*, the photo, and the model note *Predicted chance of remembering unaided: NN%. Starts at the open prompt. Model `mlp-sim-8567dcad-4da811-kn9ivuvw`*; the hint ladder *Open*, *Hint 1* … |
| 4.6 | 4:34 | **Progress** tab. Pause on the summary and *Session by session* (Session 1). Under *Memory by memory*, click the memory you recorded "with a hint". | Report card: *Recall support score*, *On their own*, *Mean hint level*, *Response time*, *Resonance*. The sheet: *Predicted chance of remembering it on their own now: NN%* and the attempt (*Session 1 · …*) |
| 4.7 | 4:46 | Close the sheet. **Schedule** tab. | *Suggested next session* with a date two days from today; *At least 2 days after the last practice session, so memories have time to settle.*; *N memories due* with reasons *not practised yet* and *predicted recall 0.xx is below 0.6*; **Start now** (do not click) |

## 3. If something goes wrong

| Symptom | Cause | Fix |
|---|---|---|
| Ask answers with a bullet list ("Here are the memories that best match…") instead of the 1992/1993 answer | the jollof detail was confirmed before asking (the recorded answer is keyed on the chunk text) | Review → *Recently confirmed* → **Undo** as Ada Bell, then ask again. If it still lists, cut to [`screenshots/m4_ask_citation_desktop.png`](../screenshots/m4_ask_citation_desktop.png) captioned "Milestone 4 screenshot" |
| The Lagos question gets an answer instead of *No memory found* | a chunk scored above the threshold | skip that half of 4.2 and drop the line "Ask about something nobody shared…" |
| Review buttons are greyed out | no reviewer chosen | choose **Ada Bell (daughter)** in *Who is reviewing?* |
| A banner says the family is read-only, or a 403 toast | the stack was started with `PUBLIC_DEMO=true` | `make down`, set `PUBLIC_DEMO=false` in `.env`, `FRONTEND_PORT=3001 make run` |
| The jollof card is missing from Review | confirmed in an earlier take | *Recently confirmed* → **Undo** (as Ada Bell); the card returns to the queue |
| The cue says *Recall model unavailable: this cue comes from the baseline order.* | recall-service is not running | `docker compose ps`; restart the stack. If there is no time, keep the take and say "if the model is down, the session falls back to a fixed order" (that is the designed fallback) |
| *Nothing more to revisit in this session* | every memory was already cued in this session | **End session** and start a new one |
| Progress shows more than one session | earlier takes recorded sessions (they cannot be undone) | fine for the video ("Session 2"); for a clean slate, `make demo-reset FAMILY=fam-okafor CONFIRM=1` ([above](#reset-before-recording)), then reload the browser. Not `make clean`: that also deletes the pilot families |
| The whole local stack will not start | | record parts 1-3 and 5-6 anyway; for part 4 use the Milestone 4 screenshots in [`screenshots/`](../screenshots/README.md) (`m4_memories_desktop.png`, `m4_review_desktop.png`, `m4_ask_citation_desktop.png`, `m4_session_desktop.png`, `m4_progress_desktop.png`, `m4_schedule_desktop.png`), captioned "Milestone 4 screenshots", and say so in the narration |

## 4. Reset between takes

1. **Review** → *Recently confirmed* → **Undo** on the jollof detail (as Ada Bell). The fact
   goes back to *Details the models suggested* and the chunk is rebuilt without it.
2. Check with the first `curl` in pre-flight.
3. Sessions stay recorded; that only changes the Progress numbers.

## 5. After recording

- Total length 6:00 or less; MP4 (H.264 + AAC); 1920×1080 (720p minimum).
- Watch it once for: no pilot family name or photo on screen, no claim that the
  local demo is the cloud app, every caption on a Milestone 4 screenshot present.
- Send the cut to Patrick (TF) if time allows; submit by 10:00 PM ET.
