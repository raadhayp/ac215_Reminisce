"""Pilot follow-up sessions: from call recordings to scored recall attempts (`followup.py ...`).

Runs on a team laptop, never in a container (like intake.py). Every personal file it writes
(transcripts, drafts, the review sheet) goes to FOLLOWUP_WORK_DIR, which must be outside the
repository (default ~/reminisce-followup-review).

    followup.py transcribe --calls-dir DIR --parsed PATH   local speech-to-text, word timestamps
    followup.py draft --real-dir DIR [--llm]               segment + score each memory, write
                                                           review.md and review.csv
    followup.py load [--to-db]                             read the human-corrected review.csv,
                                                           write attempts.parquet + manifest.json
                                                           (and optionally the database rows)

Transcription is local (faster-whisper, dependency group `transcribe`), so audio never leaves
the laptop. The optional `--llm` pass sends one memory's transcript segment plus that memory's
verified facts to OpenAI (the provider participants consented to), after printing a cost
estimate.
"""

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import followup_score as score

WORK_DIR = Path(os.environ.get("FOLLOWUP_WORK_DIR", "~/reminisce-followup-review")).expanduser()
WHISPER_MODEL = os.environ.get("FOLLOWUP_WHISPER_MODEL", "large-v3-turbo")
REPO = Path(__file__).resolve().parents[2]


class FollowupError(Exception):
    """A problem the operator must fix; printed without a traceback."""


def check_outside_repo(path: Path, allow_real_data: bool = False) -> Path:
    """Refuse a folder inside the repository: personal files must never be committed.

    With allow_real_data, data/raw/real/ (gitignored, versioned with DVC) is also accepted.
    """
    path = path.expanduser().resolve()
    if allow_real_data and path.is_relative_to(REPO / "data" / "raw" / "real"):
        return path
    if path.is_relative_to(REPO):
        raise FollowupError(f"work dir {path} is inside the repository; use a folder outside it")
    return path


def pilot_map(parsed_file: Path) -> dict[str, str]:
    """First name (lower case) -> pilot id, from the pilot review's parsed.json.

    Each entry's `folder` starts with the participant's first name, the same first token as
    their follow-up folder. Names never leave this mapping.
    """
    parsed = json.loads(parsed_file.read_text())
    out = {}
    for pilot_id, entry in parsed.items():
        first = entry["folder"].split()[0].lower()
        if first in out:
            raise FollowupError(f"two pilots share the first token {first!r}; map by hand")
        out[first] = pilot_id
    return out


def first_session_dates(parsed_file: Path) -> dict[str, str]:
    """pilot id -> first-session date (YYYY-MM-DD), from the folder's MM-DD-YY suffix."""
    out = {}
    for pilot_id, entry in json.loads(parsed_file.read_text()).items():
        month, day, year = entry["folder"].split()[-1].split("-")
        out[pilot_id] = f"20{year}-{month}-{day}"
    return out


def cmd_transcribe(args) -> int:
    """Transcribe every call folder's audio*.m4a locally, with word timestamps.

    Writes WORK/transcripts/<pilot>.json. Skips a pilot whose transcript already exists, so
    an interrupted run resumes. Video and chat files in the folders are never opened.
    """
    import av  # installed with faster-whisper
    from faster_whisper import WhisperModel

    work = check_outside_repo(args.work_dir)
    names = pilot_map(args.parsed)
    firsts = first_session_dates(args.parsed)
    model = None
    for folder in sorted(p for p in args.calls_dir.iterdir() if p.is_dir()):
        pilot_id = names.get(folder.name.split()[0].lower())
        if pilot_id is None:
            raise FollowupError(f"no pilot for a call folder ({folder.name.split()[0][:1]}...)")
        out = work / "transcripts" / f"{pilot_id}.json"
        if out.exists():
            print(f"{pilot_id}: transcript exists, skipped")
            continue
        audio = sorted(folder.glob("audio*.m4a"))
        if len(audio) != 1:
            raise FollowupError(f"{pilot_id}: expected one audio*.m4a, found {len(audio)}")
        with av.open(str(audio[0])) as container:
            # Zoom stamps the file when the recording is written, i.e. at the end of the call.
            stamped = container.metadata.get("creation_time")
        model = model or WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
        segments, info = model.transcribe(
            str(audio[0]), language="en", word_timestamps=True, vad_filter=False
        )
        segs = [
            {
                "start": s.start,
                "end": s.end,
                "text": s.text.strip(),
                "words": [{"start": w.start, "end": w.end, "word": w.word} for w in s.words],
            }
            for s in segments
        ]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(
                {
                    "pilot_id": pilot_id,
                    "file_stamped_at": stamped,
                    "duration_s": info.duration,
                    "first_session_date": firsts[pilot_id],
                    "whisper_model": WHISPER_MODEL,
                    "segments": segs,
                },
                indent=1,
            )
        )
        print(f"{pilot_id}: {info.duration / 60:.1f} min, {len(segs)} segments")
    return 0


def cmd_draft(args) -> int:
    """Segment and score every transcript; write drafts, review.md and review.csv."""
    work = check_outside_repo(args.work_dir)
    transcripts = sorted((work / "transcripts").glob("pilot-*.json"))
    if not transcripts:
        raise FollowupError("no transcripts; run `followup.py transcribe` first")
    calls = [json.loads(t.read_text()) for t in transcripts]
    memories = {c["pilot_id"]: score.load_memories(args.real_dir / c["pilot_id"]) for c in calls}
    drafts = [score.draft_call(c, memories[c["pilot_id"]]) for c in calls]
    if args.llm:
        from followup_llm import llm_pass

        drafts = llm_pass(drafts, calls, memories, args.budget, args.yes, work)
    (work / "drafts.json").write_text(json.dumps(drafts, indent=1))
    rows = [row for d in drafts for row in d["rows"]]
    write_review_csv(work / "review.csv", rows)
    (work / "review.md").write_text(score.review_markdown(drafts, calls))
    print(f"{len(rows)} draft rows -> {work / 'review.md'} and {work / 'review.csv'}")
    return 0


def write_review_csv(path: Path, rows: list[dict]) -> None:
    """One row per memory; the human edits the score columns and sets confirmed=yes."""
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=score.CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def cmd_load(args) -> int:
    """Read the corrected review.csv; write attempts.parquet + manifest.json (+ the DB rows)."""
    import followup_loader as loader

    work = check_outside_repo(args.work_dir)
    with (work / "review.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    calls = {
        c["pilot_id"]: c
        for c in (json.loads(t.read_text()) for t in (work / "transcripts").glob("pilot-*.json"))
    }
    attempts = loader.attempts_from_review(rows, calls, allow_unconfirmed=args.allow_unconfirmed)
    out = check_outside_repo(args.out_dir, allow_real_data=True)
    manifest = loader.write_outputs(attempts, out)
    print(f"wrote {manifest['n_attempts']} attempts to {out} ({manifest['scored_by']})")
    if args.to_db:
        from reminisce_common import db
        from reminisce_common.config import get_settings

        with db.connect(get_settings()) as conn:
            counts = loader.load_to_db(conn, attempts)
        print(f"database: {counts}")
    return 0


COMMANDS = {"transcribe": cmd_transcribe, "draft": cmd_draft, "load": cmd_load}


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Command-line arguments for every subcommand."""
    parser = argparse.ArgumentParser(prog="followup", description=__doc__.splitlines()[0])
    parser.add_argument("--work-dir", type=Path, default=WORK_DIR)
    sub = parser.add_subparsers(dest="command", required=True)

    tr = sub.add_parser("transcribe", help="local speech-to-text with word timestamps")
    tr.add_argument("--calls-dir", type=Path, required=True)
    tr.add_argument("--parsed", type=Path, required=True, help="the pilot review's parsed.json")

    dr = sub.add_parser("draft", help="segment + score each memory, write the review sheet")
    dr.add_argument("--real-dir", type=Path, default=Path("data/raw/real"))
    dr.add_argument("--llm", action="store_true", help="add the OpenAI scoring pass")
    dr.add_argument(
        "--budget", type=float, default=float(os.environ.get("FOLLOWUP_LLM_BUDGET_USD", "3"))
    )
    dr.add_argument("--yes", action="store_true", help="skip the cost confirmation prompt")

    ld = sub.add_parser("load", help="read the corrected review.csv and write the rows")
    ld.add_argument("--out-dir", type=Path, default=WORK_DIR / "out")
    ld.add_argument("--to-db", action="store_true", help="also write sessions + recall_attempts")
    ld.add_argument(
        "--allow-unconfirmed",
        action="store_true",
        help="keep machine scores: dry runs, or rows cross-checked by a second model",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run one subcommand; operator errors print a message and exit 2."""
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return COMMANDS[args.command](args)
    except FollowupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
