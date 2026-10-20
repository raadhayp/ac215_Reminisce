# Real-data collection protocol

Real data comes from the team and friends: healthy adults, the baseline of the cognitive
spectrum. No patients and no health information are collected.

## Roles

- **Person A** — the person whose memory it is (the "focal person").
- **Person B** — plays the family member who uploads it.

This mirrors the real product flow: a relative uploads, the focal person later remembers.

## Steps

1. **Consent first.** Explain to Person A (and anyone visible or named) that the photo, notes
   and optional voice note will be stored in a private Google Cloud bucket, used only for
   this course project, never committed to git, and deleted on request. Record
   `consent: true` only after a clear yes. Items without it are rejected by the collector.
2. **Pick a photo.** Person A chooses a photo they have a real connection to. Prefer photos
   where everyone shown has agreed.
3. **Tell the memory.** Person A explains the memory to Person B: who was there, where, when,
   what happened, why it matters.
4. **Write the notes.** Person B writes 3–5 sentences in their own words, plus the structured
   fields (approximate date, place, people), exactly as they would in the app.
5. **Optional voice note.** Person A records a short voice note (30–90 seconds) describing
   the photo naturally. Hesitations are fine; do not re-record for fluency.
6. **External model consent (separate).** Ask whether the photos and notes may be sent to
   OpenAI for transcription, photo description and extraction. Set
   `allow_external_models: true` in the manifest only after a clear yes. Without it (the
   default) the family is processed offline: events are built from the notes, with no API
   calls, even when the system runs with `MOCK_MODELS=false`. In our pilot, only Zani's
   photos were approved for OpenAI processing.
7. **Resonance (optional).** Person A rates how much the memory resonates: high / medium / low.
8. **Add it to the manifest** (see below) and push with DVC.

## Files

```
data/raw/real/<family_id>/manifest.yaml    # copy of data/real_template/manifest.example.yaml
data/raw/real/<family_id>/media/<photo>.jpg
data/raw/real/<family_id>/media/<voice>.m4a
```

```bash
uvx --from 'dvc[gs]==3.67.1' dvc add data/raw/real
git add data/raw/real.dvc && git commit -m "Add real data batch"
make data-push
```

`data/raw/real/` is gitignored; only the small `.dvc` pointer is committed. Graders run on
synthetic data and need no access to the bucket.

## Withdrawal

To remove someone's data: delete their items from the manifest and media folder, run
`dvc add` + `make data-push`, and run `make clean && make run` to rebuild the graph without
them. (Old objects can also be removed from the bucket with `dvc gc --cloud`.)
