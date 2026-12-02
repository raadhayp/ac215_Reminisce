# Real-data collection protocol

Real data comes from the team, friends and classmates: healthy adults, the baseline of the
cognitive spectrum. No patients and no health information are collected. We have 2 team
participants (`data-v2.1`) and a 10-person pilot batch (`data-v3`, below).

Participant materials, all in [`docs/collection/`](collection/):

| File | Use |
|---|---|
| [`recruiting_post.md`](collection/recruiting_post.md) | The Ed post asking classmates to take part |
| [`participant_guide.md`](collection/participant_guide.md) | One page to send a participant before the session |
| [`consent_script.md`](collection/consent_script.md) | The exact words to read before recording any consent |

## Roles

- **Person A**: the person whose memory it is (the "focal person").
- **Person B**: a friend who plays the family member who uploads it.
- **Operator**: a team member running the intake tool. Often also Person B.

This mirrors the real product: a relative uploads, the focal person later remembers.

## The session

1. **Consent first.** Read [`consent_script.md`](collection/consent_script.md) to Person A.
2. **Create the family** (once per participant). The tool asks the external-model question
   from the script and records the answer:

   ```bash
   make intake ARGS="new-family --family-id p-07 --focal-name 'Sam Rivera' --focal-birth-year 2003"
   ```

   Use a neutral id such as `p-07`, not a name. Ids starting with `fam-` or `gen-` are
   reserved for synthetic data.
3. **Pick a photo.** Person A chooses a photo they have a real connection to. Prefer photos
   where everyone shown has agreed.
4. **Tell the memory.** Person A tells Person B who was there, where, when, what happened and
   why it matters.
5. **Write the notes.** Person B writes 3 to 5 sentences in their own words, plus the date,
   place and people, exactly as they would in the app.
6. **Optional voice note.** Person A records 30 to 90 seconds about the photo. Hesitations are
   fine; do not re-record for fluency.
7. **Add the item.** The tool asks the per-item consent question and saves nothing without a
   typed `yes`:

   ```bash
   make intake ARGS="add-item --family-id p-07 --photo ~/Desktop/IMG_2041.HEIC \
     --uploader 'Lee Park' --relationship friend \
     --notes 'Sam saw her first concert in Boston with Lee...' \
     --date 2021-06 --place 'Boston, MA' --people 'Sam, Lee' --voice ~/Desktop/concert.m4a"
   ```

8. **Check and publish** at the end of the session:

   ```bash
   make intake ARGS="validate"   # the collector's own checks, no database needed
   make intake ARGS="status"     # counts per participant, no names
   make intake ARGS="publish"    # validate, dvc add data/raw/real, dvc push, print git commands
   ```

   Then run the printed `git add data/raw/real.dvc`, `git commit` and `git tag data-vN`.

## The November 2026 pilot batch (data-v3)

Ten friends of a team member each sent 5 photos, a text file with a short written description
of each photo, and **one** recording in which they talk through all 5 memories. Description and
recording were made on the same day, with no prompts or hints from us. Everyone consented to
storage in our private bucket and to processing by external models
(`allow_external_models: true`).

How this differs from the session above:

| Protocol above | Pilot batch |
|---|---|
| Person A tells, Person B writes the notes | **Person A and Person B are the same person.** Each participant wrote their own descriptions, so the uploader is the focal person with relationship `self` |
| One voice note per photo | One recording per person, cut into 5 per-memory clips (below) |
| Date, place, people typed by Person B | Taken from the participant's own labelled lines (`Date/Time:`, `Location:`, `People involved:`, `Age:`). Two participants wrote free text with no labels; for them only a year that appears in the text is used as the date |
| Birth year asked directly | Not collected. Estimated as (year of memory − stated age), median over the person's memories. For the two participants with no ages, the median of the other eight is used. It only affects the life-period label |

Preparation steps, run by the operator on a laptop before `make intake`:

1. **Pairing photos and descriptions.** Photos and descriptions are numbered 1 to 5 by the
   participant. Each pair was checked with one gpt-5-mini call (photo + description: match or
   not, with a confidence). If any pair scored below 0.8, all 25 photo/description pairs for
   that person were scored and the assignment with the highest total was used.
2. **Splitting the recording.** whisper-1 transcribed each recording with segment and word
   timestamps. gpt-5-mini assigned transcript segments to the 5 written memories (the
   recording does not have to follow the written order). ffmpeg cut one clip per memory
   (mono, 16 kHz AAC, metadata removed). Talk before the first memory and between memories
   that belongs to no memory is left out of the clips.
3. **The full recording is kept** next to the clips, with its metadata removed, under
   `data/raw/real/<family_id>/originals/`. It is versioned with the rest of the batch but not
   loaded by the collector.
4. Every pairing and cut, with its confidence, is written to a review file kept outside the
   repository. Anything below 0.8 is listed first so a team member can check it. A wrong cut
   is fixed by re-cutting the clip and running the intake again.
5. The written description is stored word for word as the item's notes. The labelled fields
   are copied without rewording; dates are reduced to `YYYY` or `YYYY-MM` by a fixed rule.
   No model output is ever written into the notes or the labelled fields.

Family ids are `pilot-01` … `pilot-10`. The mapping from id to person is kept only in the
review file, never in the repository.

## What the tool does to every item

| Step | Why |
|---|---|
| Asks for consent and refuses anything but `yes` | No item exists without recorded consent |
| Converts HEIC to JPEG | iPhones save HEIC; the pipeline and browsers expect JPEG |
| Re-encodes the photo from its pixels only | Drops EXIF metadata: camera, time and GPS location |
| Downscales to 1600 px on the longest side | Enough for the vision model, smaller in the bucket |
| Stores files as `media/<sha256 prefix>.<ext>` | File names like `Sam_birthday.jpg` reveal nothing |
| Refuses a photo whose sha256 is already in the manifest | No duplicate items |
| Accepts only MP3, M4A, WAV, WebM or OGG voice notes up to 25 MB | The same rules as the app |
| Validates the manifest against the collector's schema | Bad data is caught at the laptop, not in the pipeline |

Voice notes are stored byte for byte; the tool cannot rewrite audio metadata without extra
software. Record them with an app that does not save location (on iPhone, turn off
"Location-based naming" in Voice Memos), or skip the voice note.

## Files

```
data/raw/real/<family_id>/manifest.yaml       # written by the intake tool
data/raw/real/<family_id>/media/<hash>.jpg
data/raw/real/<family_id>/media/<hash>.m4a
```

`data/raw/real/` is gitignored; only the small `data/raw/real.dvc` pointer is committed.
Graders run on synthetic data and need no access to the bucket. The manifest format is still
`data/real_template/manifest.example.yaml`, so a manifest can be read and fixed by hand.

## External models

Without `allow_external_models: true` (the default is false) a family is processed offline:
events are built from the notes, with no API calls, even when the system runs with
`MOCK_MODELS=false`. In the team pilot only Zani's photos were approved for OpenAI processing; all 10 pilot-batch
participants approved it.

## Withdrawal

To remove someone's data: delete their folder under `data/raw/real/`, run
`make intake ARGS="publish"`, and run `make clean && make run` to rebuild the graph without
them. Old objects can also be removed from the bucket with `dvc gc --cloud`. Confirm to the
person by message when it is done.

## Remote collection: what Milestone 4 delivers

Milestone 4 delivers the in-app contributor flow: the Upload view asks the same consent
questions as this tool (storing and using the memory is required; outside AI services are a
separate, optional yes), and the server strips photo metadata by re-encoding the pixels. It
runs locally. The cloud app keeps uploads switched off (`PUBLIC_DEMO=true`) until it has
login and per-family accounts in Milestone 5, because without them anyone with the link could
upload into any family. Until then, real items still go through a team member and this tool.

To grow the pilot we will ask for more contributors on the course forum (Ed), with the
participant guide in [`collection/`](collection/).
