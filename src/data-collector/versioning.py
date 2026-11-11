"""The data version ID: one short string that names exactly which data a run used.

    syn-<hash of data/synthetic/families>+gen-<hash of GENERATED_DIR or none>+real-<DVC md5 or none>

- syn: the hand-built seed families in git. Changes whenever any of their files changes.
- gen: the generated datasets, hashed from the files on disk the same way as syn. We hash the
  directory itself, not its .dvc pointer, because right after `make synth` the pointer is
  missing or stale until someone runs `dvc add`; the files are what the collector loaded.
- real: the directory hash DVC writes into data/raw/real.dvc, so it changes whenever someone
  `dvc add`s new real photos.

"none" means that part was not loaded in this run. The ID is stored in
pipeline_runs.data_version and shown in the UI footer.
"""

import hashlib
from pathlib import Path

import yaml

IGNORED = {".DS_Store", ".gitkeep"}


def dir_hash(directory: Path) -> str:
    """First 8 hex of sha256 over sorted 'relative/path:filehash' lines for every file."""
    lines = []
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        if path.name in IGNORED:
            continue
        rel = path.relative_to(directory).as_posix()
        lines.append(f"{rel}:{hashlib.sha256(path.read_bytes()).hexdigest()}")
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:8]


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
    gen = dir_hash(generated_dir) if generated_loaded else "none"
    real = real_hash(dvc_file) if real_loaded else "none"
    return f"syn-{dir_hash(synthetic_dir / 'families')}+gen-{gen}+real-{real}"
