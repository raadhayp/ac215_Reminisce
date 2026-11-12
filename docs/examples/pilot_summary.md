# Pilot batch summary (data-v3)

Aggregates only. No descriptions, transcripts, names or photos appear here or anywhere else in
the repository. The data itself is in the private bucket through DVC (`data/raw/real.dvc`,
tag `data-v3`); how it was collected and prepared is in
[`../real_data_protocol.md`](../real_data_protocol.md#the-november-2026-pilot-batch-data-v3).

## What was collected

| | Value |
|---|---|
| Participants | 10 (healthy adults, friends of a team member), families `pilot-01` … `pilot-10` |
| Memories | 50 (5 per person), each a photo + written description + voice clip |
| Consent | all 10: storage in our private bucket and processing by external models |
| Collection dates | 9 to 11 November 2026, description and recording on the same day, no prompts |
| Ingested with real models | 100 of 100 media items `done` (50 photos, 50 voice clips), 0 failed; 50 memory events |

## The memories

| | Value |
|---|---|
| Life period (from date and estimated birth year) | young adult 34, childhood 12, unknown 4 |
| Date precision | month 42, year 2, day 1, decade 1, unknown 4 |
| Memory age in years (n = 46 dated) | median 0, IQR 0–2, range 0–9, mean 1.4 |
| Words per written description | median 16, IQR 12–24, range 7–82, mean 23 |

Participants are 18 to 20 years old (estimated from their stated ages) and most chose recent
photos: 27 of the 46 dated memories are from 2026. This is the healthy, young end of the
spectrum and is far from the target population. It is the right first check of the pipeline,
not a sample to draw conclusions about recall.

## Voice

| | Value |
|---|---|
| Recorded audio | 72.7 min (10 recordings, one per person) |
| Audio in per-memory clips | 67.1 min (the rest is introductions and closing remarks) |
| Clip length, seconds | median 81, IQR 58–98, range 27–199 |
| Speech rate, words per minute | median 151, IQR 132–164, range 107–204 |
| Pauses over 1 s, per minute | median 3.2, IQR 2.3–3.8, range 0.7–6.6 |
| Pause length (gaps over 0.25 s, n = 767), seconds | median 0.64, IQR 0.40–1.08, max 4.58 |

Speech rate and pauses come from whisper-1 word timestamps. They are the inputs the voice
features in later milestones will use; here they only describe the batch.

## Preparation quality

| Check | Result |
|---|---|
| Photo ↔ description pairing (gpt-5-mini, confidence) | median 0.86; 13 of 50 pairs below 0.8, listed for a manual check |
| Pairings changed by the best-assignment step | 1 person (two photos swapped relative to the description numbers) |
| One photo with no matching description | 1 (kept by elimination, confidence 0.14, flagged) |
| Audio cut confidence (gpt-5-mini) | median 0.95, range 0.85–0.98; none below 0.8 |
| Recordings that followed the written order | 10 of 10 |
| Processing failures | 0 |

Low-confidence pairs are not errors. Most are photos that show little of what the text
describes (a meal, a room, a view). All are in the private review file for a team member to
confirm; a wrong pair is fixed by re-running the intake for that person.

## Retrieval check (local, one query per family)

For each family, gpt-5-mini wrote one short search a relative might type for one memory,
reusing at most two content words from the description. `POST /retrieve` (k = 5) then searched
that family's memories. Only the rank of the intended memory and its cosine score are reported.

| Family | Target memory | Hit rank | Score |
|---|---|---|---|
| pilot-01 | 1 | 1 | 0.705 |
| pilot-02 | 2 | 1 | 0.665 |
| pilot-03 | 3 | 1 | 0.691 |
| pilot-04 | 4 | 1 | 0.687 |
| pilot-05 | 5 | 1 | 0.597 |
| pilot-06 | 1 | 1 | 0.710 |
| pilot-07 | 2 | 1 | 0.759 |
| pilot-08 | 3 | 1 | 0.768 |
| pilot-09 | 4 | 1 | 0.646 |
| pilot-10 | 5 | 1 | 0.731 |

10 of 10 at rank 1. With only 5 memories per family this is an easy test: it shows that
retrieval works on real, informal text, not that it would hold with hundreds of memories.

## Cost

| Step | Cost |
|---|---|
| Preparation: whisper-1 on the full recordings (72.7 min) | $0.44 |
| Preparation: 190 pairing calls + 10 segmentation calls (gpt-5-mini) | $0.16 |
| Ingestion with real models: whisper-1 on the clips (67.1 min), photo descriptions and event extraction | about $0.77 (estimate; the processor does not record token usage per call) |
| Retrieval queries (10 gpt-5-mini calls) | under $0.01 |
| **Total** | **about $1.37** |

Every real model response was recorded in `data/cache/real` (DVC), so the pilot replays in
mock mode with no API key.

## What comes next

A follow-up session 2 to 3 weeks after the first one turns this baseline into recall data:
see [`../collection/followup_session.md`](../collection/followup_session.md).
