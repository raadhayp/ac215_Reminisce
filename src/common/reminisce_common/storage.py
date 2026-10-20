"""Where media files live: the local disk or Google Cloud Storage.

STORAGE_BACKEND picks where *new* uploads are written:
- local: UPLOAD_DIR/<family_id>/<sha256><ext>, URI `file:///...`
- gcs:   gs://GCS_BUCKET/uploads/<family_id>/<sha256><ext>

Reading dispatches on the URI scheme, so a deployment can read old local files and new GCS
files side by side. Cloud Run (Milestone 3) has no persistent disk, which is why uploads
must be able to go to GCS. Credentials for GCS come from Application Default Credentials:
a read-only mounted key file locally (docker-compose.gcp.yml), the attached service
account on Cloud Run. No key is ever passed in code.
"""

import hashlib
import io
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO
from urllib.parse import unquote, urlparse

from reminisce_common.config import Settings, get_settings


def sha256_bytes(data: bytes) -> str:
    """Content hash used for idempotency (media_items is unique on family_id + sha256)."""
    return hashlib.sha256(data).hexdigest()


def path_to_uri(path: Path) -> str:
    """file:// URI for a local absolute path."""
    return path.resolve().as_uri()


def _gcs_client():
    from google.cloud import storage as gcs  # optional extra: reminisce-common[gcs]

    return gcs.Client()


def save(data: bytes, *, family_id: str, filename: str, settings: Settings | None = None) -> str:
    """Store an uploaded file and return its URI. Content-addressed, so re-saving is a no-op."""
    settings = settings or get_settings()
    ext = Path(filename).suffix.lower()
    name = f"{family_id}/{sha256_bytes(data)}{ext}"
    if settings.storage_backend == "gcs":
        if not settings.gcs_bucket:
            raise ValueError("STORAGE_BACKEND=gcs requires GCS_BUCKET")
        blob = _gcs_client().bucket(settings.gcs_bucket).blob(f"uploads/{name}")
        blob.upload_from_string(data)
        return f"gs://{settings.gcs_bucket}/uploads/{name}"
    dest = settings.upload_dir / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        dest.write_bytes(data)
    return path_to_uri(dest)


def read_bytes(uri: str) -> bytes:
    """Return the full contents of a stored file."""
    parsed = urlparse(uri)
    if parsed.scheme == "file":
        return Path(unquote(parsed.path)).read_bytes()
    if parsed.scheme == "gs":
        return _gcs_client().bucket(parsed.netloc).blob(parsed.path.lstrip("/")).download_as_bytes()
    raise ValueError(f"Unsupported storage URI: {uri}")


def open(uri: str) -> BinaryIO:  # noqa: A001 — mirrors the spec's storage.open(uri)
    """Open a stored file for reading (binary)."""
    return io.BytesIO(read_bytes(uri))


@contextmanager
def local_path(uri: str) -> Iterator[Path]:
    """Give a real filesystem path for a URI (downloads GCS objects to a temp file)."""
    parsed = urlparse(uri)
    if parsed.scheme == "file":
        yield Path(unquote(parsed.path))
        return
    suffix = Path(parsed.path).suffix
    with tempfile.NamedTemporaryFile(suffix=suffix) as tmp:
        tmp.write(read_bytes(uri))
        tmp.flush()
        yield Path(tmp.name)
