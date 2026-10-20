"""The data version ID: one short string that names exactly which data a run used.

    syn-<first 8 hex of sha256 over the sorted synthetic file hashes>+real-<DVC md5 or none>

- The synthetic part changes whenever any committed synthetic file changes (git tracks it).
- The real part is the directory hash DVC writes into data/raw/real.dvc, so it changes
  whenever someone `dvc add`s new real photos. "none" means no real data was tracked.

The ID is stored in pipeline_runs.data_version and shown in the UI footer.
"""

import hashlib
from pathlib import Path

import yaml

IGNORED = {".DS_Store", ".gitkeep"}


def synthetic_hash(synthetic_dir: Path) -> str:
    """sha256 over 'relative/path:filehash' lines for every synthetic file, sorted."""
    lines = []
    for path in sorted(p for p in synthetic_dir.rglob("*") if p.is_file()):
        if path.name in IGNORED:
            continue
        rel = path.relative_to(synthetic_dir).as_posix()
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


def data_version_id(synthetic_dir: Path, dvc_file: Path, real_loaded: bool = True) -> str:
    """Combine both parts into the data version ID.

    `real_loaded=False` (no real manifests were found, e.g. the grader's run without GCS
    access) gives "real-none" even if git has a .dvc file: the version must describe the data
    the containers actually consumed, not data they could not see.
    """
    real = real_hash(dvc_file) if real_loaded else "none"
    return f"syn-{synthetic_hash(synthetic_dir)}+real-{real}"
