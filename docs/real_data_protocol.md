# Real-data collection protocol

Real data comes from the team, friends and classmates: healthy adults, the baseline of the
cognitive spectrum. No patients and no health information are collected. The target for
Milestone 3 is 10 participants (we have 2).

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
`MOCK_MODELS=false`. In the pilot, only Zani's photos were approved for OpenAI processing.

## Withdrawal

To remove someone's data: delete their folder under `data/raw/real/`, run
`make intake ARGS="publish"`, and run `make clean && make run` to rebuild the graph without
them. Old objects can also be removed from the bucket with `dvc gc --cloud`. Confirm to the
person by message when it is done.

## Next step: remote collection (Milestone 3)

Once the app runs on Cloud Run, participants will be able to upload their own photos through
the app, with the same consent questions and the same metadata stripping on the server. Until
then, every item goes through a team member and this tool.
