"""The data version ID names exactly the data the collector loaded, and nothing else."""

import json

from versioning import GENERATED_PATTERN, data_version_id, families_hash, real_hash


def family(folder, photo=b"photo", notes="At the lake."):
    """A minimal family.json with one photo, plus a voice-note script file it doesn't reference."""
    folder.mkdir(parents=True)
    (folder / "media").mkdir()
    (folder / "media" / "m01_photo.jpg").write_bytes(photo)
    upload = {"photo": {"file": "media/m01_photo.jpg"}, "notes": notes}
    (folder / "family.json").write_text(json.dumps({"memories": [{"uploads": [upload]}]}))
    (folder / "media" / "m01_voice.mp3.script.txt").write_text("unused by the collector")


def dirs(tmp_path):
    """A seed folder and a generated dataset `v2` with one family each; no .dvc file."""
    synthetic = tmp_path / "synthetic"
    family(synthetic / "families" / "fam-a")
    generated = synthetic / "generated"
    family(generated / "v2" / "families" / "gen-v2-001")
    (generated / "v2" / "report.md").write_text("report v1")
    return synthetic, generated, tmp_path / "missing.dvc"


def version(synthetic, generated, dvc, **loaded):
    return data_version_id(
        synthetic,
        generated,
        dvc,
        generated_loaded=loaded.get("gen", False),
        real_loaded=loaded.get("real", False),
    )


def test_version_is_deterministic_and_names_unloaded_parts_none(tmp_path):
    synthetic, generated, dvc = dirs(tmp_path)
    first = version(synthetic, generated, dvc)
    assert first == version(synthetic, generated, dvc)
    assert first.startswith("syn-") and first.endswith("+gen-none+real-none")


def test_family_json_and_its_media_change_the_id(tmp_path):
    synthetic, generated, dvc = dirs(tmp_path)
    before = version(synthetic, generated, dvc, gen=True)
    (generated / "v2" / "families" / "gen-v2-001" / "media" / "m01_photo.jpg").write_bytes(b"new")
    after_photo = version(synthetic, generated, dvc, gen=True)
    assert after_photo != before and after_photo.split("+")[0] == before.split("+")[0]
    (synthetic / "families" / "fam-a" / "family.json").write_text(
        json.dumps({"memories": [{"uploads": [{"photo": {"file": "media/m01_photo.jpg"}}]}]})
    )
    assert version(synthetic, generated, dvc, gen=True).split("+")[0] != before.split("+")[0]


def test_reports_scripts_and_other_files_do_not_change_the_id(tmp_path):
    synthetic, generated, dvc = dirs(tmp_path)
    before = version(synthetic, generated, dvc, gen=True)
    (generated / "v2" / "report.md").write_text("report v2, corrected")
    (generated / "v2" / "labels.json").write_text("{}")
    (synthetic / "families" / "fam-a" / "media" / "m01_voice.mp3.script.txt").write_text("edited")
    (synthetic / "families" / "fam-a" / "media" / "stray.jpg").write_bytes(b"not referenced")
    assert version(synthetic, generated, dvc, gen=True) == before


def test_seed_hash_ignores_generated_data(tmp_path):
    synthetic, generated, dvc = dirs(tmp_path)
    seed_before = version(synthetic, generated, dvc).split("+")[0]
    (generated / "v2" / "families" / "gen-v2-001" / "media" / "m01_photo.jpg").write_bytes(b"x")
    assert version(synthetic, generated, dvc).split("+")[0] == seed_before
    assert families_hash(generated, GENERATED_PATTERN) != "none"


def test_real_hash_reads_dvc_file(tmp_path):
    dvc = tmp_path / "real.dvc"
    dvc.write_text("outs:\n- md5: 0123456789abcdef.dir\n  path: real\n")
    assert real_hash(dvc) == "01234567"


def test_real_part_is_none_when_no_real_data_was_loaded(tmp_path):
    synthetic, generated, _ = dirs(tmp_path)
    dvc = tmp_path / "real.dvc"
    dvc.write_text("outs:\n- md5: 0123456789abcdef.dir\n  path: real\n")
    assert version(synthetic, generated, dvc).endswith("+real-none")
    assert version(synthetic, generated, dvc, real=True).endswith("+real-01234567")
