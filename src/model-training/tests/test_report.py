"""The experiments report and the --compare page, rendered from small hand-made result files."""

import json

import pytest

from trainer import experiments, report


def _m(auc, log_loss, ece=0.02):
    """One metrics dict in the shape metrics.evaluate returns."""
    return {"auc": auc, "log_loss": log_loss, "brier": 0.2, "ece": ece, "n": 100}


def _run(family, auc, log_loss, **extra):
    """One saved run result (what experiments.save writes per run)."""
    return {
        "family": family,
        "name": f"run-{family}",
        "run_url": None,
        "params": {},
        "metrics": _m(auc, log_loss),
        **extra,
    }


def _final(auc=0.71, data_version="v-toy"):
    """A final.json: test metrics, the true-p ceiling, the manifest and per-memory results."""
    group = {"cues": 40, "memories": 4, "observed": 0.5, "predicted": 0.55, "gap": 0.05}
    return {
        "family": "hlr",
        "data_version": data_version,
        "manifest": {"counts": {"families": 12, "sessions": 300, "attempts": 4800}},
        "metrics": _m(auc, 0.6),
        "oracle_true_p": _m(0.8, 0.5),
        "per_memory": {
            "trajectory": {
                "memory_runs": 30,
                "share_improving": 0.4,
                "share_declining": 0.1,
                "mean_observed_change": 0.05,
                "mean_predicted_change": 0.04,
                "change_correlation": None,  # rendered as n/a
                "change_mae": 0.1,
            },
            "calibration": {
                "memories": 8,
                "median_gap": 0.07,
                "p90_gap": 0.2,
                "share_within_0_10": 0.6,
            },
            "by_life_period": [{**group, "life_period": "childhood"}],
            "by_emotional_weight": [{**group, "weight": 4}],
        },
    }


def _policy():
    """A policy.json with one mean row, one paired difference and one sensitivity row."""
    diff = {
        "comparison": "adaptive_select - baseline",
        "group": "all",
        "metric": "composite",
        "diff": 0.03,
        "ci_low": 0.01,
        "ci_high": 0.05,
    }
    sens = {
        "weights": "default",
        "w_recall_res_hint": "0.6/0.2/0.2",
        "diff": 0.02,
        "ci_low": -0.01,
        "ci_high": 0.04,
        "verdict": "no clear difference",
    }
    mean = {
        "policy": "adaptive",
        "composite": 0.5,
        "recall_score": 0.6,
        "unaided_rate": 0.3,
        "hint_cost": 1.2,
        "resonance_high": 0.4,
        "failed_attempts": 0.8,
        "coverage_ok": 1.0,
    }
    return {
        "units": 20,
        "sessions": 30,
        "means": [mean],
        "differences": [diff],
        "sensitivity": [sens],
        "sensitivity_select": [sens],
    }


def _write(folder, name, payload):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(payload))


@pytest.fixture
def results(tmp_path, monkeypatch):
    """A full results folder (E1-E5, selection, final, policy); RESULTS/FIGURES point at it."""
    folder = tmp_path / "results"
    e1 = [_run("constant", 0.5, 0.69), _run("per_memory", 0.6, 0.66)]
    e3 = [
        _run("hlr", 0.70, 0.62, params={"l2": 0.01}),
        _run("hlr", 0.69, 0.63),
        _run("logistic", 0.68, 0.64),
    ]
    _write(folder, "E1", e1)
    _write(folder, "E2", [_run("hlr", 0.65, 0.65, feature_set="history")])
    _write(folder, "E3", e3)
    _write(folder, "selection", experiments.select(e1, e3))
    _write(folder, "final", _final())
    _write(folder, "E4", [_run("hlr", 0.6, 0.66, train_rule="power_law", test_rule="exponential")])
    _write(folder, "E5", [_run("hlr", 0.7, 0.62, train_share=1.0, train_families=6)])
    _write(folder, "policy", _policy())
    monkeypatch.setattr(experiments, "RESULTS", folder)
    monkeypatch.setattr(experiments, "FIGURES", tmp_path / "figures")
    return folder


def test_full_report_has_every_section_with_the_saved_numbers(results, tmp_path):
    """Every result file becomes its section, and the numbers are the ones in the JSON."""
    text = report.write(tmp_path / "docs" / "experiments.md").read_text()
    for heading in (
        "## E1",
        "## E2",
        "## E3",
        "## Selection",
        "## Test set",
        "## Per-memory",
        "## E4",
        "## E5",
        "## Policy comparison",
    ):
        assert heading in text
    assert "Data version: `v-toy` (12 families, 300 sessions, 4800 cues)" in text
    assert "**Selected: hlr**" in text
    assert "| hlr | 0.710 | 0.6000 |" in text  # test-set row of the selected model
    assert "| power_law | exponential |" in text  # E4 train rule -> test rule
    assert "| hlr | 100% | 6 |" in text  # E5 share of train families


def test_e3_section_shows_the_best_run_per_family(results, tmp_path):
    """E3 lists one row per family: the run with the lowest validation log-loss."""
    text = report.write(tmp_path / "experiments.md").read_text()
    assert "3 runs. Best run per family" in text
    assert '| hlr | {"l2": 0.01} | 0.700 | 0.6200 |' in text
    assert "| hlr | {} | 0.690" not in text  # the worse hlr run is left out


def test_missing_numbers_render_as_n_a():
    """None and NaN are shown as n/a instead of crashing the format."""
    assert report._f(None) == "n/a" and report._f(float("nan")) == "n/a"
    assert report._f(0.12345, 2) == "0.12"


def test_figures_are_linked_relative_to_the_page(results, tmp_path):
    """Figure links work from wherever the page is written."""
    text = report.write(tmp_path / "docs" / "experiments.md").read_text()
    assert "](../figures/calibration_test.png)" in text
    assert "](../figures/trajectory.png)" in text


def test_empty_results_write_only_the_title(tmp_path, monkeypatch):
    """With no result files the page has the title and no experiment sections."""
    monkeypatch.setattr(experiments, "RESULTS", tmp_path / "none")
    text = report.write(tmp_path / "experiments.md").read_text()
    assert text.startswith("# Recall model experiments")
    assert "## " not in text


def test_no_winner_is_reported_with_its_reason(tmp_path, monkeypatch):
    """When the calibration gate rejects everything, the page says why nothing was selected."""
    e1 = [
        {**_run("constant", 0.5, 0.69), "metrics": _m(0.5, 0.69, ece=0.3)},
        {**_run("per_memory", 0.6, 0.66), "metrics": _m(0.6, 0.66, ece=0.3)},
    ]
    _write(tmp_path / "r", "selection", experiments.select(e1, []))
    monkeypatch.setattr(experiments, "RESULTS", tmp_path / "r")
    text = report.write(tmp_path / "experiments.md").read_text()
    assert "**No model selected:** every candidate has validation ECE above" in text
    assert "Rejected by the calibration gate: ['constant', 'per_memory']" in text


def test_compare_puts_each_complete_folder_on_one_row(results, tmp_path):
    """--compare: one row per version with selection + final; incomplete folders are skipped."""
    v3 = tmp_path / "v3"
    _write(v3, "selection", json.loads((results / "selection.json").read_text()))
    _write(v3, "final", _final(auc=0.75, data_version="v3-toy"))
    _write(tmp_path / "half", "selection", {})  # no final.json: skipped
    out = report.compare(
        {"v2": results, "v3": v3, "half": tmp_path / "half"}, tmp_path / "cmp.md", "a note"
    )
    text = out.read_text()
    assert "a note" in text
    assert "| v2 | `v-toy` | 12 | 4800 | hlr (E3) | 0.710 |" in text
    assert "| v3 | `v3-toy` |" in text and "| half |" not in text
    # v2 has E5 and policy files; v3 has neither, so its last columns are n/a.
    assert "| 0.700 | 0.030 [0.010, 0.050] | 0.070 |" in text
    assert "| n/a | n/a | 0.070 |" in text
