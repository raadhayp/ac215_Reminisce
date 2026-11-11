"""End to end in mock mode: the ci dataset is valid, reproducible and keeps truth separate."""

import json

from conftest import CONFIGS

from generator.__main__ import main


def files(folder):
    """{relative path: bytes} for every file under a folder."""
    return {
        p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
    }


def test_ci_dataset_passes_validation(ci_dataset):
    out, truth = ci_dataset
    report = json.loads((out / "report.json").read_text())
    assert report["passed"]
    assert report["counts"]["families_written"] == 2
    assert all(c["status"] in ("pass", "skipped") for c in report["checks"].values())
    families = sorted(p.name for p in (out / "families").iterdir())
    assert families == ["gen-ci-001", "gen-ci-002"]  # gen-<dataset>-<nnn>
    for family in families:
        media = out / "families" / family / "media"
        assert any(media.glob("*_photo.jpg"))
    assert (out / "labels.json").exists() and (out / "report.md").exists()


def test_small_dataset_reports_skipped_rate_checks(ci_dataset):
    out, _ = ci_dataset
    report = json.loads((out / "report.json").read_text())
    assert report["checks"]["coverage"]["status"] == "skipped"
    assert report["checks"]["hard_cases"]["status"] == "skipped"
    assert "SKIPPED (n too small)" in (out / "report.md").read_text()


def test_voice_notes_have_scripts_with_fillers(ci_dataset):
    out, _ = ci_dataset
    scripts = list((out / "families").rglob("*.script.txt"))
    assert scripts
    for script in scripts:
        text = script.read_text().lower()
        assert any(f in text for f in ("um", "uh", "like", "..."))
        assert script.with_name(script.name.removesuffix(".script.txt")).exists()


def test_same_config_and_seed_give_identical_output(ci_dataset, tmp_path):
    out, truth = ci_dataset
    out2, truth2 = tmp_path / "out", tmp_path / "truth"
    args = [
        "run",
        "--config",
        str(CONFIGS / "ci.yaml"),
        "--out",
        str(out2),
        "--truth-out",
        str(truth2),
    ]
    assert main(args) == 0
    assert files(out) == files(out2)
    assert files(truth) == files(truth2)


def test_ground_truth_never_lands_in_the_dataset(ci_dataset):
    out, truth = ci_dataset
    assert sorted(p.name for p in truth.glob("gen-*.json")) == [
        "gen-ci-001.json",
        "gen-ci-002.json",
    ]
    assert not list(out.rglob("truth_specs.json"))
    for path in out.rglob("*.json"):
        text = path.read_text()
        assert "baseline_strength" not in text and 'forgetting_rule"' not in text


def test_truth_folder_under_synthetic_fails_validation(dataset_copy, tmp_path):
    out, truth = dataset_copy
    bad = tmp_path / "data" / "synthetic" / "truth"
    bad.parent.mkdir(parents=True)
    truth.rename(bad)
    args = [
        "validate",
        "--config",
        str(CONFIGS / "ci.yaml"),
        "--out",
        str(out),
        "--truth-out",
        str(bad),
    ]
    assert main(args) == 1
    report = json.loads((out / "report.json").read_text())
    assert report["checks"]["isolation_files"]["status"] == "fail"


def test_steps_run_one_at_a_time(tmp_path):
    out, truth = tmp_path / "out", tmp_path / "truth"
    common = ["--config", str(CONFIGS / "ci.yaml"), "--out", str(out)]
    assert main(["plan", *common, "--truth-out", str(truth)]) == 0
    assert (out / "specs.json").exists() and (truth / "truth_specs.json").exists()
    assert main(["write", *common]) == 0
    assert len(list(out.glob("families/*/family.json"))) == 2
    assert main(["media", *common]) == 0
    assert main(["truth", *common, "--truth-out", str(truth)]) == 0
    assert main(["validate", *common, "--truth-out", str(truth)]) == 0


def test_media_skips_existing_seed_files(tmp_path):
    """`make synthetic-media` in mock mode on the seed families changes nothing."""
    import shutil

    from reminisce_common.testing import repo_root

    seed = repo_root() / "data" / "synthetic" / "families" / "fam-russo"
    shutil.copytree(seed, tmp_path / "families" / "fam-russo")
    before = files(tmp_path)
    assert main(["media", "--out", str(tmp_path)]) == 0
    assert files(tmp_path) == before


def test_report_models_come_from_the_run_logs_not_current_settings(dataset_copy):
    """A real dataset re-validated in mock mode keeps its real models in the report."""
    out, truth = dataset_copy
    write_log = json.loads((out / "write_log.json").read_text())
    write_log.update(writer="llm", model="gpt-writer-x")
    (out / "write_log.json").write_text(json.dumps(write_log))
    media_log = json.loads((out / "media_log.json").read_text())
    media_log["models"] = {"image": "image-model-y", "tts": "tts-model-z"}
    (out / "media_log.json").write_text(json.dumps(media_log))

    args = [
        "validate",
        "--config",
        str(CONFIGS / "ci.yaml"),
        "--out",
        str(out),
        "--truth-out",
        str(truth),
    ]
    assert main(args) == 0  # conftest runs everything with MOCK_MODELS=true
    models = json.loads((out / "report.json").read_text())["models"]
    assert models["writer"] == "gpt-writer-x"
    assert models["image"] == "image-model-y" and models["tts"] == "tts-model-z"
    assert "gpt-writer-x" in (out / "report.md").read_text()
    assert "mock" not in models["writer"]


def test_media_log_records_the_models_of_the_run_that_made_files(ci_dataset):
    out, _ = ci_dataset
    media_log = json.loads((out / "media_log.json").read_text())
    assert media_log["models"] == {"image": "placeholder (mock)", "tts": "placeholder (mock)"}
    report = json.loads((out / "report.json").read_text())
    assert report["models"]["writer"] == "template (mock)"
    assert report["models"]["image"] == "placeholder (mock)"
