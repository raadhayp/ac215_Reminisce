"""The data version ID: one short string that names exactly which data a run used.

    syn-<seed families hash>+gen-<generated families hash | none>+real-<DVC md5 | none>

- syn and gen hash only what the collector loads: every family.json and the photos and voice
  notes it references. Reports, logs, labels and scripts next to them do not change the ID,
  so fixing a dataset's report leaves its version alone. We hash the files on disk, not a
  .dvc pointer, because right after `make synth` the pointer is missing or stale.
- real: the directory hash DVC writes into data/raw/real.dvc, so it changes whenever someone
  `dvc add`s new real photos.

"none" means that part was not loaded in this run. The ID is stored in
pipeline_runs.data_version and shown in the UI footer.
"""

import hashlib
import json
from pathlib import Path

import yaml

SEED_PATTERN = "families/*/family.json"  # under SYNTHETIC_DIR
GENERATED_PATTERN = "*/families/*/family.json"  # under GENERATED_DIR


def _sha(path: Path) -> str:
    """sha256 of a file's bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def families_hash(root: Path, pattern: str) -> str:
    """First 8 hex of sha256 over 'relative/path:filehash' lines for every family.json under
    `root` matching `pattern` and every media file it references (sorted, so order-free)."""
    lines = []
    for family_file in sorted(root.glob(pattern)):
        family = json.loads(family_file.read_text())
        media = [
            note["file"]
            for memory in family["memories"]
            for upload in memory["uploads"]
            for note in (upload["photo"], upload.get("voice_note") or {})
            if note.get("file")
        ]
        for path in [family_file, *(family_file.parent / m for m in media)]:
            lines.append(f"{path.relative_to(root).as_posix()}:{_sha(path)}")
    return hashlib.sha256("\n".join(sorted(set(lines))).encode()).hexdigest()[:8]


def real_hash(dvc_file: Path) -> str:
    """md5 of the real-data directory from its .dvc file, or 'none'."""
    if not dvc_file.is_file():
        return "none"
    meta = yaml.safe_load(dvc_file.read_text()) or {}
    outs = meta.get("outs") or [{}]
    md5 = str(outs[0].get("md5", "")).removesuffix(".dir")
    return md5[:8] if md5 else "none"


def data_version_id(
    synthetic_dir: Path,
    generated_dir: Path,
    dvc_file: Path,
    *,
    generated_loaded: bool,
    real_loaded: bool,
) -> str:
    """Combine the three parts into the data version ID.

    A part is "none" when that data was not loaded in this run (generated data not requested
    in SYNTHETIC_SETS, or no real manifests found, e.g. the grader's run without GCS access),
    even if git has a .dvc pointer for it: the version must describe the data the containers
    actually consumed, not data they could not see.
    """
    gen = families_hash(generated_dir, GENERATED_PATTERN) if generated_loaded else "none"
    real = real_hash(dvc_file) if real_loaded else "none"
    return f"syn-{families_hash(synthetic_dir, SEED_PATTERN)}+gen-{gen}+real-{real}"
