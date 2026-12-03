"""The recall-model pipeline (KFP v2) for Vertex AI Pipelines.

    simulate -> featurize -> train -> evaluate -> register

Every step is a container step that runs the model-training image with one `trainer`
subcommand (src/model-training/trainer/pipeline_steps.py), so the pipeline holds no ML code
of its own and `make pipeline-local` runs exactly the same commands without Vertex.

Artifacts are passed as paths. On Vertex, each output path is under /gcs/<bucket>/..., Cloud
Storage mounted as a folder, so the trainer reads and writes plain files.

Compile-time settings (environment variables, read when this file is compiled):
    TRAINER_IMAGE   image to run (default: the local tag; pipeline-run uses Artifact Registry)
    GCP_PROJECT     for the W&B secret's resource name (empty: W&B runs offline)
    WANDB_ENTITY, WANDB_BASE_URL, WANDB_PROJECT   W&B settings, not secret
The W&B key itself never appears here: the steps read it from Secret Manager.
"""

import os

from kfp import dsl

IMAGE = os.environ.get("TRAINER_IMAGE", "reminisce-model-training:local")
TRAINER = ["python", "-m", "trainer"]


def wandb_env() -> dict[str, str]:
    """Env vars that let a step log to W&B online, or force offline if no project is set."""
    project = os.environ.get("GCP_PROJECT")
    if not project:
        return {"WANDB_MODE": "offline"}
    return {
        "WANDB_API_KEY_SECRET": f"projects/{project}/secrets/wandb-api-key/versions/latest",
        "WANDB_ENTITY": os.environ.get("WANDB_ENTITY", ""),
        "WANDB_BASE_URL": os.environ.get("WANDB_BASE_URL", ""),
        "WANDB_PROJECT": os.environ.get("WANDB_PROJECT", "reminisce-recall"),
    }


@dsl.container_component
def simulate(
    inputs_uri: str,
    generated: str,
    seeds: str,
    sessions: int,
    dataset: dsl.Output[dsl.Dataset],
):
    """Simulated sessions from family.json files + hidden ground truth (only step that reads it)."""
    return dsl.ContainerSpec(
        image=IMAGE,
        command=TRAINER,
        args=[
            "simulate",
            "--inputs",
            inputs_uri,
            "--out",
            dataset.path,
            "--generated",
            generated,
            "--seeds",
            seeds,
            "--sessions",
            sessions,
        ],
    )


@dsl.container_component
def featurize(dataset: dsl.Input[dsl.Dataset], features: dsl.Output[dsl.Dataset]):
    """Feature rows (shared reminisce_common.features) with the train/val/test family split."""
    return dsl.ContainerSpec(
        image=IMAGE,
        command=TRAINER,
        args=["featurize", "--data", dataset.path, "--out", features.path],
    )


@dsl.container_component
def train(features: dsl.Input[dsl.Dataset], config: str, model: dsl.Output[dsl.Model]):
    """Fit the configured model on the training families; logs the run to W&B."""
    return dsl.ContainerSpec(
        image=IMAGE,
        command=TRAINER,
        args=[
            "train",
            "--data",
            features.path,
            "--config",
            config,
            "--out",
            model.path,
            "--alias",
            "candidate",
        ],
    )


@dsl.container_component
def evaluate(
    features: dsl.Input[dsl.Dataset],
    model: dsl.Input[dsl.Model],
    evaluation: dsl.Output[dsl.Artifact],
    models_root: str,
):
    """Validation metrics, the per-memory baseline, production re-scored, and the gate."""
    return dsl.ContainerSpec(
        image=IMAGE,
        command=TRAINER,
        args=[
            "evaluate",
            "--data",
            features.path,
            "--model",
            model.path,
            "--out",
            evaluation.path,
            "--models-root",
            models_root,
        ],
    )


@dsl.container_component
def register(model: dsl.Input[dsl.Model], evaluation: dsl.Input[dsl.Artifact], models_root: str):
    """Copy the model to <models_root>/<version>/; alias production if the gate passed."""
    return dsl.ContainerSpec(
        image=IMAGE,
        command=TRAINER,
        args=[
            "register",
            "--model",
            model.path,
            "--evaluation",
            evaluation.path,
            "--models-root",
            models_root,
        ],
    )


@dsl.pipeline(
    name="reminisce-recall",
    description="Simulate sessions, featurize, train, evaluate and register the recall model.",
)
def recall_pipeline(
    inputs_uri: str,
    models_root: str,
    data_version: str = "",
    generated: str = "v2,v3",
    seeds: str = "1,2,3",
    sessions: int = 30,
    config: str = "configs/recall.yaml",
):
    """The whole training workflow. `data_version` is recorded for the run's lineage only;
    the simulator computes the dataset's own version from its inputs."""
    sim = simulate(inputs_uri=inputs_uri, generated=generated, seeds=seeds, sessions=sessions)
    feats = featurize(dataset=sim.outputs["dataset"])
    model = train(features=feats.outputs["features"], config=config)
    evaluation = evaluate(
        features=feats.outputs["features"], model=model.outputs["model"], models_root=models_root
    )
    reg = register(
        model=model.outputs["model"],
        evaluation=evaluation.outputs["evaluation"],
        models_root=models_root,
    )
    for task in (model, reg):  # the steps that talk to W&B
        for name, value in wandb_env().items():
            task.set_env_variable(name, value)
    for task in (sim, feats, model, evaluation, reg):
        task.set_cpu_limit("4").set_memory_limit("16G")
