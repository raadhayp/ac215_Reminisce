"""Real-memory intake: a guided CLI for adding consented real memories (`make intake ARGS=...`).

Runs on a team laptop, never in a container. Replaces hand-editing manifest.yaml:

    intake new-family --family-id ID --focal-name NAME --focal-birth-year YYYY
    intake add-item   --family-id ID --photo PATH --uploader NAME --relationship REL --notes TEXT
                      [--voice PATH] [--date D] [--place P] [--people "A, B"] [--caption C]
    intake validate   check every family with the collector's own validator (no database)
    intake status     counts per family and progress toward the participant target, no names
    intake publish    validate, then dvc add + dvc push data/raw/real, then print git commands

Privacy rules enforced here: consent is asked for every item and nothing is written
without a typed "yes"; photos are re-encoded so EXIF metadata (including GPS) is dropped;
HEIC photos become JPEG; files are stored under content-hash names, never the original
file name; the same photo cannot be added twice.
"""

import argparse
import hashlib
import io
import logging
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import yaml
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from loaders import load_real
from reminisce_common.dates import parse_year
from reminisce_common.family_data import RealManifest
from reminisce_common.validation import DataValidationError, validate_all

register_heif_opener()  # lets Pillow open .heic/.heif photos from phones

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".webm", ".ogg"}  # the same set the app accepts
MAX_PHOTO_BYTES = 30 * 1024 * 1024  # phone HEIC/JPEG originals; stored copies are much smaller
MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_EDGE = 1600  # longest side of the stored photo, in pixels
PARTICIPANT_TARGET = 10
FAMILY_ID = re.compile(r"^[a-z0-9][a-z0-9-]{2,40}$")
RESERVED_PREFIXES = ("fam-", "gen-")  # seed and generated families

EXTERNAL_MODEL_QUESTION = (
    "May this family's photos, notes and voice notes be sent to OpenAI for transcription, "
    "photo description and event extraction? Without this, they are processed from the notes "
    "only. Type 'yes' to allow, anything else to decline: "
)
ITEM_CONSENT_QUESTION = (
    "Read the consent script (docs/collection/consent_script.md) to the person this memory "
    "belongs to. Did they, and everyone shown or named who could be asked, say yes? "
    "Type 'yes' to record consent: "
)


class IntakeError(Exception):
    """A problem the operator must fix; printed without a traceback."""


def ask_yes(question: str) -> bool:
    """True only for an explicit 'yes' (case-insensitive). Anything else is a no."""
    return input(question).strip().lower() == "yes"


def manifest_path(real_dir: Path, family_id: str) -> Path:
    return real_dir / family_id / "manifest.yaml"


def read_manifest(real_dir: Path, family_id: str) -> dict:
    path = manifest_path(real_dir, family_id)
    if not path.is_file():
        raise IntakeError(f"no family {family_id!r}; run `intake new-family` first")
    return yaml.safe_load(path.read_text())


def write_manifest(real_dir: Path, family_id: str, manifest: dict) -> None:
    """Validate against the collector's schema, then write."""
    RealManifest.model_validate(manifest)
    path = manifest_path(real_dir, family_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True))


# --- Media ---------------------------------------------------------------------------------


def clean_photo(source: Path) -> bytes:
    """Open any supported photo (incl. HEIC), apply its rotation, downscale, re-encode as JPEG.

    Only pixels are copied into a new image, so no EXIF block (camera, time, GPS) survives.
    """
    if source.suffix.lower() not in PHOTO_EXTS:
        raise IntakeError(f"unsupported photo type {source.suffix}; use {sorted(PHOTO_EXTS)}")
    if source.stat().st_size > MAX_PHOTO_BYTES:
        raise IntakeError(f"photo is larger than {MAX_PHOTO_BYTES // 2**20} MB")
    with Image.open(source) as original:
        upright = ImageOps.exif_transpose(original).convert("RGB")
    upright.thumbnail((MAX_EDGE, MAX_EDGE))
    pixels_only = Image.new("RGB", upright.size)
    pixels_only.paste(upright)
    out = io.BytesIO()
    pixels_only.save(out, "JPEG", quality=88)
    return out.getvalue()


def check_audio(source: Path) -> bytes:
    """Accept only the app's audio types and sizes; returns the file's bytes unchanged."""
    if source.suffix.lower() not in AUDIO_EXTS:
        raise IntakeError(f"unsupported audio type {source.suffix}; use {sorted(AUDIO_EXTS)}")
    if source.stat().st_size > MAX_AUDIO_BYTES:
        raise IntakeError(f"voice note is larger than {MAX_AUDIO_BYTES // 2**20} MB")
    return source.read_bytes()


def store(family_dir: Path, data: bytes, ext: str) -> tuple[str, str]:
    """Save under media/<sha256 prefix><ext>; returns (relative path, full sha256)."""
    digest = hashlib.sha256(data).hexdigest()
    rel = f"media/{digest[:16]}{ext}"
    dest = family_dir / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        dest.write_bytes(data)
    return rel, digest


def known_hashes(family_dir: Path, manifest: dict) -> set[str]:
    """sha256 of every photo already in the manifest (hashing files for older items)."""
    hashes = set()
    for item in manifest.get("items", []):
        if item.get("sha256"):
            hashes.add(item["sha256"])
        elif (family_dir / item["media_file"]).is_file():
            hashes.add(hashlib.sha256((family_dir / item["media_file"]).read_bytes()).hexdigest())
    return hashes


# --- Commands ------------------------------------------------------------------------------


def cmd_new_family(args) -> int:
    """Create data/raw/real/<id>/manifest.yaml after asking the external-model question."""
    family_id = args.family_id
    if not FAMILY_ID.match(family_id) or family_id.startswith(RESERVED_PREFIXES):
        raise IntakeError(
            "family id: 3-41 lowercase letters, digits or '-', not starting with fam- or gen-"
        )
    if manifest_path(args.real_dir, family_id).exists():
        raise IntakeError(f"family {family_id!r} already exists")
    allow = ask_yes(EXTERNAL_MODEL_QUESTION)
    manifest = {
        "family_id": family_id,
        "family_name": args.family_name or family_id,
        "allow_external_models": allow,
        "focal_person": {"name": args.focal_name, "birth_year": args.focal_birth_year},
        "people": [],
        "items": [],
    }
    write_manifest(args.real_dir, family_id, manifest)
    print(f"created {family_id} (external models {'allowed' if allow else 'not allowed'})")
    return 0


def cmd_add_item(args) -> int:
    """Add one consented photo (+ optional voice note) to a family's manifest."""
    family_dir = args.real_dir / args.family_id
    manifest = read_manifest(args.real_dir, args.family_id)
    if args.date:
        try:
            parse_year(args.date)
        except ValueError as exc:
            raise IntakeError(str(exc)) from exc
    photo = clean_photo(args.photo)
    digest = hashlib.sha256(photo).hexdigest()
    if digest in known_hashes(family_dir, manifest):
        raise IntakeError("this photo is already in the manifest")
    audio = check_audio(args.voice) if args.voice else None
    if not ask_yes(ITEM_CONSENT_QUESTION):
        print("no consent recorded: nothing was saved")
        return 1

    photo_rel, digest = store(family_dir, photo, ".jpg")
    item = {
        "media_file": photo_rel,
        "uploader_name": args.uploader,
        "uploader_relationship": args.relationship,
        "notes": args.notes,
        "caption": args.caption,
        "approx_date": args.date,
        "place": args.place,
        "people_mentioned": [p.strip() for p in (args.people or "").split(",") if p.strip()],
        "voice_note_file": store(family_dir, audio, args.voice.suffix.lower())[0]
        if audio
        else None,
        "emotional_weight": args.emotional_weight,
        "consent": True,
        "sha256": digest,
    }
    manifest["items"].append({k: v for k, v in item.items() if v not in (None, [])})
    known = {p["name"] for p in manifest.get("people", [])} | {manifest["focal_person"]["name"]}
    if args.uploader not in known:
        manifest.setdefault("people", []).append(
            {"name": args.uploader, "relationship": args.relationship}
        )
    write_manifest(args.real_dir, args.family_id, manifest)
    print(f"added item {len(manifest['items'])} to {args.family_id}")
    return 0


def run_validation(real_dir: Path) -> list[str]:
    """The collector's loader and validator on every real family; returns problems."""
    families = load_real(real_dir, logging.getLogger("intake"))
    try:
        validate_all(families)
    except DataValidationError as exc:
        return str(exc).splitlines()
    return []


def cmd_validate(args) -> int:
    """Run the collector's validator on every real family; exit 1 on problems."""
    problems = run_validation(args.real_dir)
    for problem in problems:
        print(f"problem: {problem}")
    print("valid" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


def cmd_status(args) -> int:
    """Counts only. Family ids often contain names, so they are hidden unless --show-ids."""
    manifests = sorted(args.real_dir.glob("*/manifest.yaml")) if args.real_dir.exists() else []
    rows = []
    for i, path in enumerate(manifests, start=1):
        m = yaml.safe_load(path.read_text())
        items = m.get("items", [])
        rows.append(
            (
                m["family_id"] if args.show_ids else f"P{i:02d}",
                len(items),
                sum(1 for it in items if it.get("voice_note_file")),
                sum(1 for it in items if it.get("consent") is True),
                "yes" if m.get("allow_external_models") else "no",
            )
        )
    print(f"{'participant':<14}{'items':>6}{'voice':>7}{'consented':>11}{'external models':>17}")
    for row in rows:
        print(f"{row[0]:<14}{row[1]:>6}{row[2]:>7}{row[3]:>11}{row[4]:>17}")
    with_items = sum(1 for r in rows if r[1] > 0)
    print(
        f"\n{len(rows)} families, {sum(r[1] for r in rows)} items; "
        f"{with_items}/{args.target} participants with at least one memory"
    )
    return 0


def cmd_publish(args) -> int:
    """Validate, then dvc add + dvc push the real data, then print the git commands."""
    problems = run_validation(args.real_dir)
    if problems:
        for problem in problems:
            print(f"problem: {problem}")
        print("not published: fix the problems above first")
        return 1
    dvc = shlex.split(os.environ.get("DVC_CMD", "dvc"))
    for step in (["add", str(args.real_dir)], ["push"]):
        result = subprocess.run([*dvc, *step], check=False)  # noqa: S603 — fixed command
        if result.returncode != 0:
            print(f"`dvc {' '.join(step)}` failed; nothing else was done")
            return result.returncode
    print(
        "\nPublished. Now record the new pointer in git:\n"
        f"  git add {args.real_dir}.dvc\n"
        "  git commit -m 'Add real data batch'\n"
        "  git tag data-vN   # the next free data-v number"
    )
    return 0


COMMANDS = {
    "new-family": cmd_new_family,
    "add-item": cmd_add_item,
    "validate": cmd_validate,
    "status": cmd_status,
    "publish": cmd_publish,
}


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Command-line arguments for every subcommand."""
    parser = argparse.ArgumentParser(prog="intake", description=__doc__.splitlines()[0])
    parser.add_argument("--real-dir", type=Path, default=Path("data/raw/real"))
    sub = parser.add_subparsers(dest="command", required=True)

    new = sub.add_parser("new-family", help="start a family manifest")
    new.add_argument("--family-id", required=True)
    new.add_argument("--focal-name", required=True)
    new.add_argument("--focal-birth-year", type=int, required=True)
    new.add_argument("--family-name")

    add = sub.add_parser("add-item", help="add one photo (+ voice note)")
    add.add_argument("--family-id", required=True)
    add.add_argument("--photo", type=Path, required=True)
    add.add_argument("--uploader", required=True)
    add.add_argument("--relationship", required=True)
    add.add_argument("--notes", required=True)
    add.add_argument("--voice", type=Path)
    add.add_argument("--date")
    add.add_argument("--place")
    add.add_argument("--people", help="comma-separated names")
    add.add_argument("--caption")
    add.add_argument("--emotional-weight", type=int, choices=range(1, 6))

    sub.add_parser("validate", help="check every real family")
    status = sub.add_parser("status", help="counts per family, no names")
    status.add_argument("--target", type=int, default=PARTICIPANT_TARGET)
    status.add_argument("--show-ids", action="store_true", help="print family ids (may be names)")
    sub.add_parser("publish", help="validate, dvc add, dvc push")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run one subcommand; operator errors print a message and exit 2."""
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return COMMANDS[args.command](args)
    except IntakeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
