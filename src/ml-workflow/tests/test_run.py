"""run.py: the submit and status commands call Vertex AI the right way (Vertex is faked)."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.cloud import aiplatform

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run  # noqa: E402


class FakeJob:
    """Stands in for aiplatform.PipelineJob and records how it was built and submitted."""

    made: list["FakeJob"] = []
    fetched = None

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.template_existed = Path(kwargs["template_path"]).exists()
        self.service_account = None
        self.resource_name = "projects/p/locations/r/pipelineJobs/reminisce-recall-1"
        FakeJob.made.append(self)

    def submit(self, service_account):
        self.service_account = service_account

    wait_error = None  # set to a RuntimeError to fake a failed run

    def wait(self):
        self.waited = True
        if FakeJob.wait_error:
            raise FakeJob.wait_error
        self.state = SimpleNamespace(name="PIPELINE_STATE_SUCCEEDED")

    def _dashboard_uri(self):
        return "https://console.example/run"

    @classmethod
    def get(cls, name):
        cls.fetched = name
        return cls.state_job


@pytest.fixture
def vertex(monkeypatch):
    """Fake aiplatform.init and PipelineJob; return the init calls."""
    inits = []
    FakeJob.made = []
    FakeJob.wait_error = None
    monkeypatch.setattr(aiplatform, "init", lambda **kw: inits.append(kw))
    monkeypatch.setattr(aiplatform, "PipelineJob", FakeJob)
    for key in ("GCP_PROJECT", "GCP_REGION", "GCS_BUCKET", "TRAIN_SA", "TRAINER_IMAGE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GCP_PROJECT", "proj")
    monkeypatch.setenv("GCS_BUCKET", "bucket")
    sys.modules.pop("pipeline", None)
    return inits


def test_submit_builds_the_job_from_env_and_args(vertex, capsys):
    rc = run.main(
        [
            "submit",
            "--inputs-uri",
            "gs://b/in",
            "--models-root",
            "gs://b/models",
            "--data-version",
            "sim-1",
        ]
    )
    assert rc == 0
    assert vertex == [{"project": "proj", "location": run.DEFAULT_REGION}]
    (job,) = FakeJob.made
    assert job.template_existed  # compiled before the job is built
    assert job.kwargs["pipeline_root"] == "gs://bucket/pipeline-root"
    assert job.kwargs["parameter_values"] == {
        "inputs_uri": "gs://b/in",
        "models_root": "gs://b/models",
        "data_version": "sim-1",
        "generated": "v2,v3",
    }
    assert job.kwargs["enable_caching"] is False
    assert job.kwargs["labels"] == {"app": "reminisce"}
    assert job.service_account == "reminisce-train@proj.iam.gserviceaccount.com"
    out = capsys.readouterr().out
    assert job.resource_name in out and "https://console.example/run" in out


def test_submit_uses_region_and_train_sa_from_env(vertex, monkeypatch):
    monkeypatch.setenv("GCP_REGION", "europe-west4")
    monkeypatch.setenv("TRAIN_SA", "other-sa")
    run.main(["submit", "--inputs-uri", "i", "--models-root", "m", "--generated", "v3"])
    assert vertex[0]["location"] == "europe-west4"
    (job,) = FakeJob.made
    assert job.service_account == "other-sa@proj.iam.gserviceaccount.com"
    assert job.kwargs["parameter_values"]["generated"] == "v3"


def test_submit_needs_a_project(vertex, monkeypatch):
    monkeypatch.delenv("GCP_PROJECT")
    with pytest.raises(KeyError):
        run.main(["submit", "--inputs-uri", "i", "--models-root", "m"])
    assert FakeJob.made == []


def test_submit_returns_at_once_without_wait(vertex):
    """Without --wait the command only submits (the laptop path, make pipeline-run)."""
    assert run.main(["submit", "--inputs-uri", "i", "--models-root", "m"]) == 0
    (job,) = FakeJob.made
    assert not hasattr(job, "waited")


def test_submit_wait_blocks_and_reports_success(vertex, capsys):
    """--wait blocks until the run ends and prints the final state."""
    assert run.main(["submit", "--inputs-uri", "i", "--models-root", "m", "--wait"]) == 0
    (job,) = FakeJob.made
    assert job.waited
    assert "finished: PIPELINE_STATE_SUCCEEDED" in capsys.readouterr().out


def test_submit_wait_fails_when_the_run_fails(vertex, capsys):
    """A failed run makes the command exit 1, so the retrain workflow stops before deploying."""
    FakeJob.wait_error = RuntimeError("Job failed with: train step")
    assert run.main(["submit", "--inputs-uri", "i", "--models-root", "m", "--wait"]) == 1
    assert "run failed: Job failed with: train step" in capsys.readouterr().out


def _job(state, *tasks):
    named = lambda s: SimpleNamespace(name=s)  # noqa: E731
    return SimpleNamespace(
        display_name="reminisce-recall",
        state=named(state),
        task_details=[SimpleNamespace(task_name=t, state=named(s)) for t, s in tasks],
    )


@pytest.mark.parametrize(
    ("state", "code"),
    [("PIPELINE_STATE_SUCCEEDED", 0), ("PIPELINE_STATE_RUNNING", 0), ("PIPELINE_STATE_FAILED", 1)],
)
def test_status_prints_steps_and_fails_only_on_failure(vertex, capsys, state, code):
    FakeJob.state_job = _job(state, ("simulate", "SUCCEEDED"), ("train", "FAILED"))
    assert run.main(["status", "projects/p/pipelineJobs/x"]) == code
    assert FakeJob.fetched == "projects/p/pipelineJobs/x"
    out = capsys.readouterr().out
    assert f"reminisce-recall: {state}" in out
    assert "simulate" in out and "train" in out


def test_compile_command_writes_the_spec(tmp_path, vertex, capsys):
    out = tmp_path / "spec.yaml"
    assert run.main(["compile", "--out", str(out)]) == 0
    assert "recall" in out.read_text()
    assert str(out) in capsys.readouterr().out


def test_unknown_command_is_rejected():
    with pytest.raises(SystemExit):
        run.main(["deploy"])
