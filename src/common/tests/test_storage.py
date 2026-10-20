"""Local storage round-trips and is content-addressed."""

import pytest

from reminisce_common import storage


def test_local_save_and_read(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", tmp_path)
    uri = storage.save(b"photo-bytes", family_id="fam-a", filename="x.JPG", settings=settings)
    assert uri.startswith("file://") and uri.endswith(".jpg")
    assert storage.read_bytes(uri) == b"photo-bytes"
    assert storage.open(uri).read() == b"photo-bytes"
    with storage.local_path(uri) as path:
        assert path.read_bytes() == b"photo-bytes"
    again = storage.save(b"photo-bytes", family_id="fam-a", filename="y.jpg", settings=settings)
    assert again == uri


def test_gcs_requires_bucket(settings, monkeypatch):
    monkeypatch.setattr(settings, "storage_backend", "gcs")
    monkeypatch.setattr(settings, "gcs_bucket", "")
    with pytest.raises(ValueError):
        storage.save(b"x", family_id="f", filename="a.jpg", settings=settings)


def test_unknown_scheme_rejected():
    with pytest.raises(ValueError):
        storage.read_bytes("ftp://nope/x")
