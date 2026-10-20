"""The data version ID is deterministic and changes when data changes."""

from versioning import data_version_id, real_hash


def test_version_is_deterministic_and_content_sensitive(tmp_path):
    (tmp_path / "a.txt").write_text("one")
    (tmp_path / ".DS_Store").write_text("ignored")
    dvc = tmp_path / "missing.dvc"
    first = data_version_id(tmp_path, dvc)
    assert first == data_version_id(tmp_path, dvc)
    assert first.startswith("syn-") and first.endswith("+real-none")
    (tmp_path / "a.txt").write_text("two")
    assert data_version_id(tmp_path, dvc) != first


def test_real_hash_reads_dvc_file(tmp_path):
    dvc = tmp_path / "real.dvc"
    dvc.write_text("outs:\n- md5: 0123456789abcdef.dir\n  path: real\n")
    assert real_hash(dvc) == "01234567"


def test_real_part_is_none_when_no_real_data_was_loaded(tmp_path):
    dvc = tmp_path / "real.dvc"
    dvc.write_text("outs:\n- md5: 0123456789abcdef.dir\n  path: real\n")
    assert data_version_id(tmp_path, dvc, real_loaded=False).endswith("+real-none")
    assert data_version_id(tmp_path, dvc, real_loaded=True).endswith("+real-01234567")
