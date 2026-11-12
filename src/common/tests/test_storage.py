"""Local storage round-trips and is content-addressed."""

import pytest

from reminisce_common import storage


def test_local_save_and_read(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", tmp_path)
    uri = storage.save(b"photo-bytes", family_id="fam-a", filename="x.JPG", settings=settings)
    assert uri.startswith("file://") and uri.endswith(".jpg")
    assert storage.read_bytes(uri, settings) == b"photo-bytes"
    assert storage.open(uri, settings).read() == b"photo-bytes"
    with storage.local_path(uri, settings) as path:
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


def test_reads_stay_inside_the_data_folders_and_bucket(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", tmp_path / "uploads")
    outside = tmp_path / "secret.txt"
    outside.write_text("not media")
    sneaky = (tmp_path / "uploads" / ".." / "secret.txt").as_uri()
    for uri in (outside.as_uri(), sneaky, "file:///etc/hosts"):
        with pytest.raises(storage.OutsideDataFolders):
            storage.read_bytes(uri, settings)
    monkeypatch.setattr(settings, "gcs_bucket", "our-bucket")
    with pytest.raises(storage.OutsideDataFolders):
        storage.check_uri("gs://someone-elses-bucket/uploads/x.jpg", settings)
    storage.check_uri("gs://our-bucket/uploads/x.jpg", settings)


def test_family_id_must_be_safe_for_a_path(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", tmp_path)
    for bad in ("../x", "fam/a", "", "FAM-A"):
        with pytest.raises(ValueError, match="invalid family id"):
            storage.save(b"x", family_id=bad, filename="a.jpg", settings=settings)
