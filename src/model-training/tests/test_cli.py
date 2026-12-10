"""The trainer CLI: argument wiring for every command, with the expensive work stubbed out."""

import json

import pandas as pd
import pytest

from trainer import __main__ as cli
from trainer import experiments, io, pipeline_steps


@pytest.fixture(autouse=True)
def _no_secret(monkeypatch):
    """main() would fetch the W&B key from Secret Manager if this were set; it never is here."""
    monkeypatch.delenv(pipeline_steps.WANDB_SECRET_ENV, raising=False)


@pytest.fixture
def features(tmp_path, toy_rows):
    """A featurize output folder: features.parquet with splits and a manifest."""
    folder = tmp_path / "features"
    folder.mkdir()
    rows = toy_rows.assign(memory_id=[f"m{i % 40}" for i in range(len(toy_rows))])
    rows.to_parquet(folder / "features.parquet", index=False)
    (folder / "manifest.json").write_text(json.dumps({"data_version": "toy-1"}))
    return folder


@pytest.fixture
def results(tmp_path, monkeypatch):
    """A results folder; RESULTS/FIGURES are restored after the test (the CLI reassigns them)."""
    monkeypatch.setattr(experiments, "RESULTS", experiments.RESULTS)
    monkeypatch.setattr(experiments, "FIGURES", experiments.FIGURES)
    return tmp_path / "results"


def _r(family, log_loss=0.6, ece=0.02):
    return {
        "family": family,
        "name": f"run-{family}",
        "params": {},
        "metrics": {"auc": 0.7, "log_loss": log_loss, "ece": ece},
    }


def test_parse_args_defaults():
    """Defaults: every experiment step, val as the train eval split, no aliases."""
    args = cli.parse_args(["experiments", "--data", "d"])
    assert args.steps == "E1,E2,E3,select,E4,E5,final,policy" and args.policy_seeds == 10
    args = cli.parse_args(
        ["train", "--data", "d", "--config", "c", "--out", "o", "--alias", "a", "--alias", "b"]
    )
    assert args.eval_split == "val" and args.alias == ["a", "b"]


def test_parse_args_rejects_an_unknown_eval_split():
    """--eval-split only accepts val or test."""
    with pytest.raises(SystemExit):
        cli.parse_args(
            ["train", "--data", "d", "--config", "c", "--out", "o", "--eval-split", "train"]
        )


def test_csv_drops_blanks_and_spaces():
    """Comma lists from the command line are trimmed and blanks are dropped."""
    assert cli._csv(" a, b,,c ") == ["a", "b", "c"]


def test_load_features_featurizes_raw_simulator_output(tmp_path, monkeypatch):
    """Without features.parquet the folder is treated as simulator output and featurized."""
    rows = pd.DataFrame({"family_id": ["f1"], "y": [1]})
    ds = {"families": "fams", "manifest": {"data_version": "raw-1"}}
    monkeypatch.setattr(cli.data, "load_dataset", lambda path: ds)
    monkeypatch.setattr(cli.data, "featurize", lambda d: rows)
    monkeypatch.setattr(cli.data, "with_splits", lambda df, fams: df.assign(split=fams))
    df, manifest = cli.load_features(str(tmp_path))
    assert manifest["data_version"] == "raw-1" and list(df["split"]) == ["fams"]


def test_featurize_copies_rows_and_manifest(features, tmp_path, capsys):
    """featurize writes the same rows and manifest to --out and prints the split sizes."""
    assert cli.main(["featurize", "--data", str(features), "--out", str(tmp_path / "out")]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["rows"] == 3000 and printed["data_version"] == "toy-1"
    assert printed["by_split"] == {"test": 500, "train": 2000, "val": 500}
    assert len(pd.read_parquet(tmp_path / "out" / "features.parquet")) == 3000


def test_train_reads_the_yaml_config(features, tmp_path, capsys):
    """train fits the family named in the config and saves the model to --out."""
    config = tmp_path / "logistic.yaml"
    config.write_text("family: logistic\nparams: {C: 0.1}\nname: cli-logistic\n")
    out = tmp_path / "model"
    args = ["train", "--data", str(features), "--config", str(config), "--out", str(out)]
    assert cli.main(args) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["name"] == "cli-logistic" and printed["family"] == "logistic"
    assert json.loads((out / "meta.json").read_text())["params"]["C"] == 0.1


def test_experiments_runs_the_requested_steps_only(features, results, monkeypatch):
    """E1 and E3 for one family: E1.json and E3-hlr.json are written, nothing else runs."""
    monkeypatch.setattr(experiments, "e1", lambda df, dv: [_r("constant")])
    monkeypatch.setattr(experiments, "e2", lambda df, dv: pytest.fail("E2 not requested"))
    monkeypatch.setattr(experiments, "e3", lambda df, dv, fams: [_r(f) for f in fams])
    args = [
        "experiments",
        "--data",
        str(features),
        "--steps",
        "E1,E3",
        "--e3-families",
        "hlr",
        "--results-dir",
        str(results),
    ]
    assert cli.main(args) == 0
    assert sorted(p.name for p in results.iterdir()) == ["E1.json", "E3-hlr.json"]
    assert json.loads((results / "E3-hlr.json").read_text())[0]["family"] == "hlr"


def test_selection_falls_back_from_e3_to_per_family_files_to_e1(results, monkeypatch):
    """Selection uses E3.json, else the per-family E3 jobs' files, else E1 (and says so)."""
    monkeypatch.setattr(experiments, "RESULTS", results)
    experiments.save("E1", [_r("constant")])
    assert cli._e3_results()[1].startswith("none: E3 not run")
    experiments.save("E3-hlr", [_r("hlr")])
    experiments.save("E3-mlp", [_r("mlp")])
    rows, tuning = cli._e3_results()
    assert tuning == "E3 (per-family jobs)" and [r["family"] for r in rows] == ["hlr", "mlp"]
    experiments.save("E3", [_r("logistic")])
    assert cli._e3_results() == ([_r("logistic")], "E3")


def test_no_winner_stops_before_later_steps(features, results, monkeypatch):
    """If selection finds no calibrated model, E4/E5/final do not run on a None winner."""
    monkeypatch.setattr(experiments, "RESULTS", results)
    experiments.save("E1", [_r("constant", ece=0.5), _r("per_memory", ece=0.5)])
    monkeypatch.setattr(experiments, "e4", lambda *a: pytest.fail("E4 must not run"))
    args = [
        "experiments",
        "--data",
        str(features),
        "--steps",
        "select,E4",
        "--results-dir",
        str(results),
    ]
    with pytest.raises(SystemExit, match="no model selected"):
        cli.main(args)
    assert json.loads((results / "selection.json").read_text())["winner"] is None


def test_later_steps_use_the_selected_winner(features, results, monkeypatch):
    """E4 adds the winner to its fixed families once; E5 and final get the winner's params."""
    monkeypatch.setattr(experiments, "RESULTS", results)
    experiments.save("selection", {"winner": "hlr", "params": {"l2": 0.01}})
    seen = {}
    monkeypatch.setattr(experiments, "e4", lambda df, dv, fams: seen.update(e4=fams) or [])
    monkeypatch.setattr(experiments, "e5", lambda df, dv, fam, p: seen.update(e5=(fam, p)) or [])

    def fake_final(df, dv, selection, model_out):
        seen["final"] = model_out
        return {"family": selection["winner"]}, object()

    monkeypatch.setattr(experiments, "final_test", fake_final)
    args = [
        "experiments",
        "--data",
        str(features),
        "--steps",
        "E4,E5,final",
        "--results-dir",
        str(results),
        "--model-out",
        "models/x",
    ]
    assert cli.main(args) == 0
    assert seen["e4"] == ("hlr", "per_memory", "logistic", "lightgbm")
    assert seen["e5"] == ("hlr", {"l2": 0.01}) and seen["final"] == "models/x"
    final = json.loads((results / "final.json").read_text())
    assert final["data_version"] == "toy-1" and final["manifest"] == {"data_version": "toy-1"}


def test_remote_results_dir_is_written_locally_then_uploaded(features, results, monkeypatch):
    """A gs:// --results-dir gets a temp folder during the run and one upload at the end."""
    monkeypatch.setattr(experiments, "e1", lambda df, dv: [_r("constant")])
    uploads = []
    monkeypatch.setattr(io, "upload_dir", lambda local, dest: uploads.append((local, dest)))
    args = [
        "experiments",
        "--data",
        str(features),
        "--steps",
        "E1",
        "--results-dir",
        "gs://bucket/results",
    ]
    assert cli.main(args) == 0
    [(local, dest)] = uploads
    assert dest == "gs://bucket/results" and (local / "E1.json").is_file()


def test_report_writes_the_page_from_the_results_dir(results, tmp_path, monkeypatch):
    """report --results-dir/--out renders that folder's results to that file."""
    monkeypatch.setattr(experiments, "RESULTS", results)
    experiments.save(
        "E1", [{**_r("hlr"), "metrics": {**_r("hlr")["metrics"], "brier": 0.2, "n": 9}}]
    )
    out = tmp_path / "page.md"
    args = [
        "report",
        "--results-dir",
        str(results),
        "--out",
        str(out),
        "--figures-dir",
        str(tmp_path / "figs"),
    ]
    assert cli.main(args) == 0
    assert "## E1" in out.read_text()


def test_report_compare_passes_labelled_folders(tmp_path, monkeypatch):
    """report --compare v2=DIR,v3=DIR hands report.compare a label -> folder map and the note."""
    seen = {}
    monkeypatch.setattr(cli.report, "compare", lambda v, out, note: seen.update(v=v, note=note))
    args = [
        "report",
        "--compare",
        "v2=a/b, v3=c",
        "--out",
        str(tmp_path / "c.md"),
        "--note",
        "hello",
    ]
    assert cli.main(args) == 0
    assert {k: str(v) for k, v in seen["v"].items()} == {"v2": "a/b", "v3": "c"}
    assert seen["note"] == "hello"


def test_simulate_parses_its_lists(monkeypatch, capsys):
    """simulate turns the comma lists into lists (seeds as ints) for pipeline_steps.simulate."""
    seen = []
    manifest = {"data_version": "sim-1", "counts": {"families": 2}}
    monkeypatch.setattr(pipeline_steps, "simulate", lambda *a: seen.append(a) or manifest)
    args = ["simulate", "--inputs", "data", "--out", "o", "--seeds", "4,5", "--sessions", "7"]
    assert cli.main(args) == 0
    assert seen == [("data", "o", ["v2"], ["baseline", "random"], [4, 5], 7)]
    assert json.loads(capsys.readouterr().out) == {"data_version": "sim-1", "families": 2}


def test_evaluate_then_register_through_the_cli(features, tmp_path, capsys):
    """evaluate writes evaluation.json; register reads it and files the model under its version."""
    model = tmp_path / "model"
    config = tmp_path / "c.yaml"
    config.write_text("family: logistic\n")
    cli.main(["train", "--data", str(features), "--config", str(config), "--out", str(model)])
    capsys.readouterr()
    ev = tmp_path / "eval"
    assert (
        cli.main(["evaluate", "--data", str(features), "--model", str(model), "--out", str(ev)])
        == 0
    )
    assert set(json.loads(capsys.readouterr().out)) == {"val", "gate"}
    assert (
        cli.main(
            [
                "register",
                "--model",
                str(model),
                "--evaluation",
                str(ev),
                "--models-root",
                str(tmp_path / "reg"),
            ]
        )
        == 0
    )
    reg = json.loads(capsys.readouterr().out)
    assert reg["alias"] in ("production", "candidate")
    assert (tmp_path / "reg" / reg["model_version"] / "registration.json").is_file()


def test_report_compare_without_out_is_a_clear_error():
    """report --compare without --out stops with a message instead of a TypeError."""
    with pytest.raises(SystemExit, match="needs --out"):
        cli.main(["report", "--compare", "v2=a,v3=b"])
