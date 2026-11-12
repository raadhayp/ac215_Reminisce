"""Read and write local paths or gs:// URIs with the same calls (gcsfs handles gs://)."""

import shutil
import tempfile
from pathlib import Path

import fsspec
import pandas as pd


def join(base: str, name: str) -> str:
    """base/name for a local path or a gs:// URI."""
    return f"{str(base).rstrip('/')}/{name}"


def read_parquet(base: str, name: str) -> pd.DataFrame:
    """One parquet file under base."""
    return pd.read_parquet(join(base, name))


def read_text(base: str, name: str) -> str:
    """One text file under base."""
    with fsspec.open(join(base, name), "r") as f:
        return f.read()


def is_remote(path: str) -> bool:
    """True for gs:// URIs."""
    return str(path).startswith("gs://")


def upload_dir(local: Path, dest: str) -> None:
    """Copy a local directory to dest (another local path or gs://bucket/prefix)."""
    if not is_remote(dest):
        if Path(dest).resolve() != Path(local).resolve():
            shutil.copytree(local, dest, dirs_exist_ok=True)
        return
    fs = fsspec.filesystem("gs")
    for f in Path(local).rglob("*"):
        if f.is_file():
            fs.put_file(str(f), join(dest, f.relative_to(local).as_posix()))


def download_dir(src: str) -> Path:
    """A local copy of src (returned as-is when already local)."""
    if not is_remote(src):
        return Path(src)
    local = Path(tempfile.mkdtemp(prefix="model-"))
    fs = fsspec.filesystem("gs")
    fs.get(src.rstrip("/") + "/", str(local), recursive=True)
    return local
