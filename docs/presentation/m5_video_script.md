# Milestone 5 video script (6 minutes)

The final video: 6:00 at a calm 140 words a minute. **Spoken text: 801 words** (only the
`>` quoted lines; counted with the command at the end). Each part says exactly what is on
screen. The shot-by-shot recording plan, with pre-flight and fallbacks, is in
[`m5_demo_checklist.md`](m5_demo_checklist.md).

**Audience:** Pavlos and the other TFs, who have never seen the project. They should leave
knowing the human problem, the three constraints that shaped every decision, how the pieces
fit, and what our evaluation found, including where it failed.

**Story arc:** a memory a photo cannot hold → three constraints → the decisions they forced →
the system, box by box → a demo that proves *guess vs. confirmed* and *recall scheduling* →
what evaluation found → challenges and next steps.

**Honesty rules for this video.** The app is live on GKE at
<https://34-117-222-47.sslip.io>, deployed by CD, and the video shows it there for a few seconds. The
demo itself runs the same containers locally (`FRONTEND_PORT=3001 make run`,
`http://localhost:3001`), because `make demo-reset` can restore the local families between
takes; the script says so. `retrain.yml` has run on GitHub
once, started by hand ([run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/49636806414)), and the gate kept the production model;
the script does not claim a promotion.
The app runs in mock mode, so Ask replays recorded model answers; the answer's fine print
says so on screen, and we do not hide it.

Every number spoken has its source in an HTML comment next to it.

| Part | Time | Words | What it answers (TF feedback) |
|---|---|---|---|
| 1. A memory a photo can't hold | 0:00–0:45 | 104 | the problem, the user |
| 2. Three constraints, three decisions | 0:45–1:36 | 119 | constraints → synthetic data, healthy baseline, provenance |
| 3. The system, box by box | 1:36–3:08 | 215 | why each technology, how they fit; deployment and scaling in ~15 s |
| 4. Demo (local) | 3:08–4:58 | 221 | guess vs. confirmed, database and index side effects, scheduling |
| 5. What evaluation found, challenges | 4:58–5:52 | 123 | methods to evaluate memory outcomes; challenges and solutions |
| 6. Close | 5:52–6:00 | 15 | |

Suggested split for two presenters: Raadhay parts 1, 2 and 6 (the opening memory is his);
Zani parts 3 to 5. One narrator also works.

---

## 1. A memory a photo can't hold (0:00–0:45)

**On screen (0:00–0:15):** Raadhay's own move-in-day photo, full screen, slow push in.
No title card yet. *(His own photo and words, from the team recording session of 20 Oct;
swap in any personal photo if he prefers.)*

> This is my move-in day at Harvard, with my mom and dad. The photo shows three people on a
> sidewalk. It doesn't show what I remember: the moment they left, and I thought, this is it,
> I'm on my own.

**On screen (0:15–0:45):** title card "Reminisce: a memory companion", then a 3-second
silent pan over the app's Memories view (Okafor family) at `localhost:3001`.

> Photos keep the scene; people keep the story, and the story fades, with age and faster with
> dementia. Looking at photos together depends on the one relative who knows the stories.
>
> Reminisce is a memory companion. Families add photos and voice notes in their own words, a
> companion runs short recall sessions, and the family sees what's coming back and when to
> practise next.

## 2. Three constraints, three decisions (0:45–1:36)

**On screen:** one slide, three rows appearing one at a time:
`Constraint → Decision` — *No patient data → healthy baseline + synthetic families + a
simulator* · *No recall history → simulate it, with hidden ground truth* · *Models make
things up → provenance: verified, unverified, conflict*. Footer: "Not a medical device. No
diagnosis."

> Three constraints shaped every decision.
>
> One: we can't collect memories from people with dementia. That's private health data, and
> we have no clinical partner. So healthy adults are our baseline and our first real users:
> ten people gave us fifty photo memories with voice notes. <!-- 10 people, 50 memories: docs/history/m3_results.md §1 (data-v3) -->
> Decline is the motivation, and the model is built for the whole spectrum.
>
> Two: a recall model needs weeks of history per person, which nobody has. So we generate it:
> synthetic families, and a simulator with hidden ground truth we can score against.
>
> Three: models make things up, and a made-up memory is worse than none. So nothing a model
> guesses is ever shown as something the family said. And Reminisce makes no diagnosis.

## 3. The system, box by box (1:36–3:08)

**On screen:** the architecture figure [`figures/architecture.png`](../figures/architecture.png)
(1920 px wide, also in [`design.md` §3](../design.md#3-solution-architecture)). Zoom into each box as it is named; a lower-third
label names the box.

**Ingestion and the memory graph (1:36–2:01).** Zoom: data-collector → data-processor →
Model adapters → PostgreSQL 17 + pgvector.

> An upload goes to the data processor. Whisper transcribes the voice note, a vision model
> describes the photo, and a language model extracts who, where and when, each tagged with its
> source. Family words are verified; model output is not. Postgres with pgvector holds the
> graph and the search index together, and every query is scoped to one family.

**Retrieval and Ask (2:01–2:11).** Zoom: api-service → Chat model.

> Each memory becomes one chunk, embedded by a small local model: no GPU, no cost. Ask answers
> only from those chunks, with citations.

**Synthetic data and the recall model (2:11–2:50).** Zoom: the "Offline: data and training"
box: synthetic-generator → session-simulator → model-training → W&B → recall-service.

> For training data, models from OpenAI, Anthropic and Google write 299 synthetic families, <!-- 299 of 300 kept, three providers: README.md, "Scale the synthetic data about 10x" row -->
> with a persona per relative. The simulator plays out 332 people, healthy to moderate
> decline, under three forgetting curves: over 400,000 recall attempts. We wrote the selection <!-- 332 people / 403,264 cues: README.md "The recall model" table; profiles and three rules: docs/synthetic_data.md (Profiles, Forgetting rules) -->
> rule before the experiments and compared six model families. An MLP won: test AUC 0.675, <!-- six families, rule first: docs/model_selection.md; MLP test AUC 0.675, ECE 0.011, ceiling 0.730: README.md "The recall model" table -->
> against a ceiling of 0.73, and well calibrated, because sessions use the probability itself.
> A Vertex AI pipeline retrains it, tracked in Weights and Biases, and promotes it only if it
> beats the baseline and production. <!-- gate: docs/model_selection.md "The deploy gate" -->

**Deployment (2:50–3:08), the Milestone 5 work, kept to about 15 seconds.** Zoom into zones ② and ⑥ of
[`figures/architecture.png`](../figures/architecture.png) (GKE serving, CI/CD), then a terminal scrolling
[`examples/k8s_scaling.log`](../examples/k8s_scaling.log) (pause on the four `Pending` pods,
then on the three `Ready` nodes). End on the live app in the browser with the address bar
visible (<https://34-117-222-47.sslip.io>). Corner insets: [`screenshots/m5_cd_run.png`](../screenshots/m5_cd_run.png)
(the CD run that deployed it) and [`src/deployment/pulumi/workloads.py`](../../src/deployment/pulumi/workloads.py)
in an editor.

> Over 650 tests guard it, every suite above 80% coverage. A Pulumi program builds our GKE <!-- 511 + 14 + 139 + 24 + 6 = 694 tests; 89-99% per suite: README.md "Testing" table -->
> cluster; here, six API replicas forced two new nodes, then <!-- 6 replicas, 1 -> 3 nodes and back: docs/deployment.md "Scaling", docs/examples/k8s_scaling.log -->
> scaled back. It's live at this address, and GitHub redeploys it on every merge. I'll demo the
> same containers locally.

## 4. Demo, running locally (3:08–4:58)

**On screen:** the app at `http://localhost:3001`, browser at 1920×1080, zoom 110%, light
theme. Family picker already set to **The Okafor family** (a synthetic sample family; never
open the picker on camera, it also lists the local pilot families). A small corner tag for the
whole part: "Running locally, mock mode: same containers as the GKE deployment".

**4.1 Memories (3:08–3:24).** Family view → **Memories** tab → open the card **Mom Becomes a
Citizen**. In the sheet, point at the conflict block (1992 — Emeka Okafor, 1993 — Ada Bell),
the ✓ *Verified: what the family told us* list and the ○ *Unverified: model suggestions,
never used as fact* list.

> This is the Okafor family, a synthetic sample. Ticks are what relatives told us. Dashed
> rings are model guesses, never used as fact. And Emeka says Mom became a citizen in 1992;
> Ada says 1993.

**4.2 Ask (3:24–3:39).** Close the sheet → **Ask** tab → type `When did Mom become a
citizen?` → Enter. Then type `What kind of car did Grandpa drive in Lagos?` → Enter.

> Ask, and the answer keeps both years instead of picking one, and cites the memory. Ask
> about something nobody shared, and it says so, without calling a model.

**4.3 Review (3:39–3:59).** **Review** tab → "Who is reviewing?" → **Ada Bell (daughter)**.
Under *Details the models suggested*, on the card **Mom Becomes a Citizen** — "The AI read
this into the notes: *Afterward, the family celebrated with jollof rice at home.*" — click
**Confirm**. Hold on the toast, then scroll to *Recently confirmed*: "Detail: … — confirmed by
Ada Bell" with **Undo**.

> In Review, Ada sees what the AI read into the notes: jollof rice at home afterwards. She
> confirms it. That never flips the model's guess. It adds a new verified fact, credited to
> Ada, logged, and she can undo it.

**4.4 Search, the index side effect (3:59–4:12).** **Search** tab → type `the day she became
a citizen` → **Search** → on the first result (Mom Becomes a Citizen) open **Retrieved chunk
text**; highlight the new line `- detail: Afterward, the family celebrated with jollof rice at
home.` under *Verified facts*, and `Summary (model-written, unverified)` below it.

> In the same database transaction, the memory's search chunk is rebuilt. The detail now sits
> under verified facts, so search and Ask can use it.

**4.5 Session (4:12–4:34).** Switch the role to **Sessions** → **Session** tab → Session type
**Adaptive** → **Start a session**. On the first cue point at the model note ("Predicted
chance of remembering unaided: NN%. Starts at the open prompt. Model `mlp-sim-…`"). Click
**Show the next hint** once → **Remembered with a hint** → resonance **High** → **Save and
continue**. Second cue: **Remembered on their own** → **Medium** → **Save and continue** →
**End session**.

> A session. The recall model picks which memory to cue and shows its prediction. We start at
> an open prompt; hints are built only from verified facts. One hint here. The next memory came
> back on its own.

**4.6 Progress (4:34–4:46).** **Progress** tab → the *Session by session* report card for
Session 1 → under *Memory by memory*, click the memory practised with a hint; the sheet shows
"Predicted chance of remembering it on their own now" and the attempt.

> Progress is the caregiver's view: what came back on its own, hints needed, response time,
> and per memory, the model's prediction now. It describes practice, not the person.

**4.7 Schedule (4:46–4:58).** **Schedule** tab → the *Suggested next session* card: the date
two days out, "At least 2 days after the last practice session…", and *memories due* with
their reasons ("not practised yet", "predicted recall 0.xx is below 0.6").

> Schedule suggests the next session at least two days out, so memories can settle, and lists <!-- MIN_GAP_DAYS = 2, TARGET_P 0.6: src/api-service/schedule.py; docs/design.md Flow 3 -->
> what's due and why: never practised, or predicted recall below 0.6.

## 5. What evaluation found, challenges (4:58–5:52)

**On screen (4:58–5:35):** a three-row slide, *Per session · Across simulated people · Real
people*, with the numbers appearing as spoken; then
[`examples/figures/trajectory.png`](../examples/figures/trajectory.png) for one second.

> Does it help? We evaluate at three levels. Per session: the report card. Across
> simulated people: adaptive against fixed order on the same people. Our pre-registered policy
> lost, and we report it; the version we ship wins by only 0.002. On real people: our ten <!-- pre-registered -0.271, selection-only +0.002 [+0.001, +0.003]: README.md "The recall model" bullets and table -->
> healthy adults saw their photos again after almost three weeks, and all fifty memories came back <!-- 50/50 unaided after 18.4-20.5 days; M3 model mean p 0.512; simulator healthy baseline 0.44: README.md "Evaluation", docs/design.md §11 -->
> unaided. Our earlier model predicted half; the simulator 44 percent. That's what a healthy
> baseline is for: it shows where calibration must start.

**On screen (5:35–5:52):** slide, two columns *Challenge → What we did*: no longitudinal data
→ simulator with hidden truth, tested on forgetting curves the model doesn't assume · models
that make things up → provenance, family review, cited answers · privacy → consent per upload,
private families, pilot data out of the cloud app.

> Our hardest challenges: no recall data, so a simulator, tested on forgetting curves the
> model doesn't assume; and privacy, so consent per upload, private families, and pilot data
> kept out of the cloud app. Next: calibrate on real sessions.

## 6. Close (5:52–6:00)

**On screen:** the Okafor *Memories* view behind a title card: "Reminisce · Raadhay Patel
and Zani Xu · github.com/raadhayp/ac215_Reminisce". With the QR code of the live app
([`screenshots/m5_qr.png`](../screenshots/m5_qr.png)).

> Reminisce: families keep their memories in their own words, and practise them together.
> Thank you.

---

## Word count

801 spoken words (5:43 at 140 wpm; the rest is click time in the demo). Recount after any
edit (strips the citation comments):

```bash
grep '^>' docs/presentation/m5_video_script.md | sed -e 's/<!--.*-->//g' -e 's/^> *//' | wc -w
```

## Recording notes

- Record at 1920×1080 (the spec's minimum is 720p), export MP4 (H.264, AAC).
- Record the demo (part 4) as one continuous take if possible; it is the part graded for
  "demo quality". Narrate over it afterwards if the timing slips.
- Only synthetic families on screen. The pilot families are loaded locally; never open the
  family picker on camera.
- Send the draft to Patrick (TF) before the final export, as he offered on 4 Dec.
