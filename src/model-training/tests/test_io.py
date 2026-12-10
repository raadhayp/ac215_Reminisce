"""Local and gs:// paths through the same io calls (gs:// replaced by a recording fake)."""

from pathlib import Path

from trainer import io


class FakeGCS:
    """Records what would have been sent to or fetched from Cloud Storage."""

    def __init__(self):
        self.put, self.got = [], []

    def put_file(self, local, remote):
        self.put.append((Path(local).name, remote))

    def get(self, remote, local, recursive):
        self.got.append((remote, recursive))


def _tree(root: Path) -> Path:
    (root / "sub").mkdir(parents=True)
    (root / "a.txt").write_text("a")
    (root / "sub" / "b.txt").write_text("b")
    return root


def test_join_handles_trailing_slashes():
    """join never doubles the separator, for local paths and gs:// URIs alike."""
    assert io.join("gs://b/p/", "x.json") == "gs://b/p/x.json"
    assert io.join("/tmp/d", "x.json") == "/tmp/d/x.json"


def test_upload_dir_copies_a_nested_local_tree(tmp_path):
    """A local destination gets every file, keeping subfolders."""
    src = _tree(tmp_path / "src")
    io.upload_dir(src, str(tmp_path / "dest"))
    assert (tmp_path / "dest" / "sub" / "b.txt").read_text() == "b"


def test_upload_dir_onto_itself_is_a_no_op(tmp_path):
    """Uploading a folder to its own path leaves it unchanged (no self-copy errors)."""
    src = _tree(tmp_path / "src")
    io.upload_dir(src, str(src))
    assert sorted(p.name for p in src.rglob("*")) == ["a.txt", "b.txt", "sub"]


def test_upload_dir_to_gcs_puts_each_file_under_the_prefix(tmp_path, monkeypatch):
    """A gs:// destination gets one put per file, at prefix/relative path."""
    fake = FakeGCS()
    monkeypatch.setattr(io.fsspec, "filesystem", lambda proto: fake)
    io.upload_dir(_tree(tmp_path / "src"), "gs://bucket/run/")
    assert sorted(fake.put) == [
        ("a.txt", "gs://bucket/run/a.txt"),
        ("b.txt", "gs://bucket/run/sub/b.txt"),
    ]


def test_download_dir_is_a_no_op_for_local_paths(tmp_path):
    """A local path is returned as-is, nothing is copied."""
    assert io.download_dir(str(tmp_path)) == tmp_path


def test_download_dir_fetches_gcs_into_a_new_temp_folder(monkeypatch):
    """A gs:// source is fetched recursively into a fresh local folder."""
    fake = FakeGCS()
    monkeypatch.setattr(io.fsspec, "filesystem", lambda proto: fake)
    local = io.download_dir("gs://bucket/model")
    assert local.is_dir() and local.name.startswith("model-")
    assert fake.got == [("gs://bucket/model/", True)]
    local.rmdir()
