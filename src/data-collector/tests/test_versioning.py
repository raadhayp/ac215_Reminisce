"""The data version ID is deterministic, changes when data changes, and names what was loaded."""

from versioning import data_version_id, dir_hash, real_hash


def make_dirs(tmp_path):
    """A seed folder with one file, a generated folder with one file, a missing .dvc file."""
    synthetic = tmp_path / "synthetic"
    (synthetic / "families").mkdir(parents=True)
    (synthetic / "families" / "a.txt").write_text("one")
    (synthetic / "families" / ".DS_Store").write_text("ignored")
    generated = synthetic / "generated"
    generated.mkdir()
    (generated / "g.txt").write_text("gen")
    return synthetic, generated, tmp_path / "missing.dvc"


def test_version_is_deterministic_and_content_sensitive(tmp_path):
    synthetic, generated, dvc = make_dirs(tmp_path)
    first = data_version_id(synthetic, generated, dvc, generated_loaded=False, real_loaded=False)
    assert first == data_version_id(
        synthetic, generated, dvc, generated_loaded=False, real_loaded=False
    )
    assert first.startswith("syn-") and first.endswith("+gen-none+real-none")
    (synthetic / "families" / "a.txt").write_text("two")
    assert (
        data_version_id(synthetic, generated, dvc, generated_loaded=False, real_loaded=False)
        != first
    )


def test_seed_hash_ignores_generated_data(tmp_path):
    synthetic, generated, dvc = make_dirs(tmp_path)
    seed_before = dir_hash(synthetic / "families")
    (generated / "g.txt").write_text("changed")
    assert dir_hash(synthetic / "families") == seed_before


def test_generated_part_hashes_the_loaded_directory(tmp_path):
    synthetic, generated, dvc = make_dirs(tmp_path)
    version = data_version_id(synthetic, generated, dvc, generated_loaded=True, real_loaded=False)
    assert f"+gen-{dir_hash(generated)}+" in version
    (generated / "g.txt").write_text("changed")
    assert (
        data_version_id(synthetic, generated, dvc, generated_loaded=True, real_loaded=False)
        != version
    )


def test_real_hash_reads_dvc_file(tmp_path):
    dvc = tmp_path / "real.dvc"
    dvc.write_text("outs:\n- md5: 0123456789abcdef.dir\n  path: real\n")
    assert real_hash(dvc) == "01234567"


def test_real_part_is_none_when_no_real_data_was_loaded(tmp_path):
    synthetic, generated, _ = make_dirs(tmp_path)
    dvc = tmp_path / "real.dvc"
    dvc.write_text("outs:\n- md5: 0123456789abcdef.dir\n  path: real\n")
    args = (synthetic, generated, dvc)
    assert data_version_id(*args, generated_loaded=False, real_loaded=False).endswith("+real-none")
    assert data_version_id(*args, generated_loaded=False, real_loaded=True).endswith(
        "+real-01234567"
    )
