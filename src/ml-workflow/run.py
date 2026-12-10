"""Compile the pipeline, submit it to Vertex AI, or check a run.

    python run.py compile [--out pipeline.yaml]
    python run.py submit  --inputs-uri gs://... --models-root gs://... [--data-version V] [--wait]
    python run.py status  JOB_NAME

`submit` reads GCP_PROJECT, GCP_REGION and GCS_BUCKET from the environment (the Makefile loads
.env), runs as the TRAIN_SA service account (default reminisce-train), puts the pipeline root
in our bucket and labels the run app=reminisce. Caching is off so every submitted run really
trains. With --wait it blocks until the run ends and fails if the run failed (the retrain
workflow, .github/workflows/retrain.yml, redeploys only after a finished run).
"""

import argparse
import os
import sys
import tempfile
from pathlib import Path

from kfp import compiler

HERE = Path(__file__).resolve().parent
DEFAULT_REGION = "us-east1"


def compile_to(path: Path) -> Path:
    """Write the pipeline spec (YAML) to path."""
    from pipeline import recall_pipeline

    compiler.Compiler().compile(recall_pipeline, str(path))
    return path


def submit(args) -> int:
    """Compile with the current settings and submit one run to Vertex AI Pipelines."""
    from google.cloud import aiplatform

    project = os.environ["GCP_PROJECT"]
    region = os.environ.get("GCP_REGION") or DEFAULT_REGION
    bucket = os.environ["GCS_BUCKET"]
    aiplatform.init(project=project, location=region)
    with tempfile.TemporaryDirectory() as tmp:
        spec = compile_to(Path(tmp) / "pipeline.yaml")
        job = aiplatform.PipelineJob(
            display_name="reminisce-recall",
            template_path=str(spec),
            pipeline_root=f"gs://{bucket}/pipeline-root",
            parameter_values={
                "inputs_uri": args.inputs_uri,
                "models_root": args.models_root,
                "data_version": args.data_version,
                "generated": args.generated,
            },
            enable_caching=False,
            labels={"app": "reminisce"},
        )
        train_sa = os.environ.get("TRAIN_SA") or "reminisce-train"
        job.submit(service_account=f"{train_sa}@{project}.iam.gserviceaccount.com")
    print(f"submitted: {job.resource_name}")
    print(f"console:   {job._dashboard_uri()}")
    if not args.wait:
        return 0
    try:
        job.wait()  # raises RuntimeError when the run failed or was cancelled
    except RuntimeError as err:
        print(f"run failed: {err}")
        return 1
    print(f"finished: {job.state.name}")
    return 0


def status(args) -> int:
    """Print the state of a pipeline run and of each of its steps."""
    from google.cloud import aiplatform

    aiplatform.init(
        project=os.environ["GCP_PROJECT"], location=os.environ.get("GCP_REGION") or DEFAULT_REGION
    )
    job = aiplatform.PipelineJob.get(args.job)
    print(f"{job.display_name}: {job.state.name}")
    for task in job.task_details:
        print(f"  {task.task_name:<12} {task.state.name}")
    return 0 if job.state.name != "PIPELINE_STATE_FAILED" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("compile")
    c.add_argument("--out", type=Path, default=HERE / "pipeline.yaml")
    s = sub.add_parser("submit")
    s.add_argument("--inputs-uri", required=True)
    s.add_argument("--models-root", required=True)
    s.add_argument("--data-version", default="")
    s.add_argument("--generated", default="v2,v3")
    s.add_argument("--wait", action="store_true", help="block until the run ends")
    st = sub.add_parser("status")
    st.add_argument("job", help="projects/.../pipelineJobs/... resource name")
    args = parser.parse_args(argv)
    if args.command == "compile":
        print(f"wrote {compile_to(args.out)}")
        return 0
    return submit(args) if args.command == "submit" else status(args)


if __name__ == "__main__":
    sys.exit(main())
