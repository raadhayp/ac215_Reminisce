# Milestone 5 video script (6 minutes)

A draft for the final video: 6:00 at a calm speaking pace (about 140 words a minute). Each
part lists what is on screen and what is said. The architecture figure in
[`design.md` §3](design.md#3-solution-architecture) is the anchor: every technical part
zooms into one box of it. Record at 1080p (the spec's minimum is 720p) and export MP4.

Audience: the course staff, who have not seen the project. They should leave knowing the
problem, why the constraints shaped the system, that the class's tools are used for real,
and what the evaluation found.

| Part | Time | Length |
|---|---|---|
| 1. The problem and the people | 0:00–1:00 | 1:00 |
| 2. The system, box by box | 1:00–3:00 | 2:00 |
| 3. How it solves the problem (live demo) | 3:00–5:00 | 2:00 |
| 4. What we learned, challenges | 5:00–5:45 | 0:45 |
| 5. Close | 5:45–6:00 | 0:15 |

---

## 1. The problem and the people (0:00–1:00)

**On screen:** a family photo on a table, then the app's Memories view on a phone.

> Everyone forgets. Remembering shared moments, and talking about them with family, gets
> harder with age, and much harder with cognitive decline. Looking at old photos together
> helps, but it usually depends on one relative who knows the stories, and nobody keeps
> track of which memories come back easily and which need a nudge.
>
> Reminisce is a memory companion. Families upload photos and voice notes about shared
> memories. A companion sits with the person for a short recall session. The family can see
> how practice is going and plan the next one.
>
> Two constraints shaped everything. First, we cannot use real memories of people with
> dementia: that is private health data, and we have no clinical partner. So healthy adults
> are our baseline and our first real users, and decline is the motivation. Second, nothing
> the system guesses may ever be presented as something the family said. And Reminisce is
> not a medical device: it makes no diagnosis.

## 2. The system, box by box (1:00–3:00)

**On screen:** the architecture figure; zoom into each box as it is named.

**Ingestion (1:00–1:30).** Zoom: data-collector, data-processor, the models.

> An upload goes through a pipeline: Whisper transcribes the voice note with word timings, a
> vision model describes the photo, and a language model extracts who, where and when, each
> field tagged with its source. A provenance layer keeps three kinds of fact apart: verified,
> in the family's own words; unverified, a model's guess; and conflicts, when two relatives
> disagree. Everything lands in Postgres with pgvector as a memory graph, scoped to one
> family in every query.

**Retrieval and Ask (1:30–1:50).** Zoom: api-service, the chat model.

> Each memory becomes one searchable chunk with a local embedding model. Ask answers a
> question only from the family's retrieved memories, cites them, and says "no memory found"
> instead of inventing one.

**Synthetic data and the recall model (1:50–2:35).** Zoom: synthetic-generator,
session-simulator, model-training, Vertex AI, W&B.

> The core model predicts whether a person will recall a memory on their own if we cue it
> now. That needs recall histories over weeks, which we cannot collect from patients. So we
> built them. A generator plans 300 families in code and has three different language
> models, from OpenAI, Anthropic and Google, write their stories with a persona per
> relative. A simulator with hidden ground truth plays out 332 people, healthy to moderate
> decline, under three different forgetting curves: over 400,000 cues. We compared six model
> families with a selection rule written before the experiments; an MLP won. It trains in a
> Vertex AI pipeline, is tracked in Weights & Biases, and is only promoted if it beats the
> baseline and the current production model and stays calibrated.

**Deployment, CI/CD (2:35–3:00), about 15 seconds of the M5 work.** Zoom: GitHub Actions,
GKE.

> Every push runs more than 650 tests with an 80% coverage gate. A merge to main deploys to
> Kubernetes on Google Cloud with Pulumi: the cluster scaled from one to three nodes when we
> pushed six API replicas, and back down. New data or model code retrains automatically,
> behind the same gate.

## 3. How it solves the problem, live (3:00–5:00)

**On screen:** the live app over HTTPS (desktop, then a phone for the session).

1. **Upload (3:00–3:20).** A photo, a few sentences, a voice note; consent checkboxes.
   > The family writes in their own words. That is the only thing treated as fact.
2. **Review (3:20–3:40).** Confirm one model guess; show the verified badge appear.
   > The model guessed "Lily was seven". A relative confirms it, and only then does it
   > become a verified fact, credited to them. It can be undone.
3. **Ask (3:40–4:00).** A suggested question; open a cited memory.
   > Answers come only from this family's memories, with the memories used.
4. **Session (4:00–4:30).** Adaptive session: the photo, the open prompt, one hint, record
   the outcome.
   > The recall model picks the memory most worth practising now. Hints are built only from
   > verified facts, from general to specific.
5. **Progress and Schedule (4:30–5:00).** The session's report card; the suggested next
   session.
   > A caregiver sees, memory by memory, what came back on its own and what needed a hint,
   > and when to practise next. This is our own evaluation of recall support: unaided rate,
   > hint cost, response time, coverage, not a score of the person.

## 4. What we learned, challenges (5:00–5:45)

**On screen:** one slide with three rows: challenge, what we did, result.

> Three challenges stood out.
>
> No real longitudinal data: we built a simulator with hidden ground truth, and tested
> the model against forgetting curves it does not assume.
>
> Models that make things up: the provenance layer, family review, and answers that cite or
> refuse.
>
> Real people, real privacy: consent per upload, every query scoped to one family, private
> families visible only to their members, and real pilot data kept out of the cloud.
>
> And one honest finding: ten healthy adults saw their photos again after about three weeks
> and recalled all fifty memories on their own. Both our simulator and our earlier model
> under-predicted them. That healthy baseline is exactly what calibrating on real people
> needs next.

## 5. Close (5:45–6:00)

**On screen:** the QR code and the URL; team names.

> Reminisce: families keep their memories, in their own words, and practise them together.
> Try it at the link. Thank you.

---

## Recording checklist

- Cloud SQL is running (`make cloud-resume`) and the cluster is healthy (`make k8s-status`);
  open the app once before recording so nothing is cold.
- Use a sample family (for example the Russo family) for the demo; never real pilot data.
- Screen at 1920×1080, browser zoom 110%, dark mode off for contrast.
- The architecture figure is exported large enough to zoom into each box without blur.
- Send the draft to the TF before the final export.
