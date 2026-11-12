"""Weights & Biases logging for training runs.

Settings come from the environment only: WANDB_API_KEY, WANDB_ENTITY, WANDB_PROJECT,
WANDB_BASE_URL (our W&B server) and WANDB_MODE. Without a key the mode defaults to offline, so
CI, tests and the grader's mock run never need an account; offline runs are written under
./wandb (gitignored).
Every run records the config, the data version ID and the git commit.
"""

import os
import subprocess
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # no display in containers
import matplotlib.pyplot as plt  # noqa: E402

PROJECT = os.environ.get("WANDB_PROJECT", "reminisce-recall")


def mode() -> str:
    """online if a key is configured (unless WANDB_MODE says otherwise), else offline."""
    return os.environ.get("WANDB_MODE") or (
        "online" if os.environ.get("WANDB_API_KEY") else "offline"
    )


def git_commit() -> str:
    """GIT_COMMIT from the environment (set in images), else the local checkout's HEAD."""
    if os.environ.get("GIT_COMMIT"):
        return os.environ["GIT_COMMIT"]
    try:
        out = subprocess.run(  # noqa: S603 — fixed command
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def start(name: str, group: str, config: dict, job_type: str = "train"):
    """Start a W&B run (or a no-op stand-in when WANDB_MODE=disabled)."""
    import wandb

    return wandb.init(
        project=PROJECT,
        entity=os.environ.get("WANDB_ENTITY") or None,
        name=name,
        group=group,
        job_type=job_type,
        config={**config, "git_commit": git_commit()},
        mode=mode(),
        reinit="finish_previous",
        settings=wandb.Settings(silent=True),
    )


def calibration_figure(reliability_rows: list[dict], title: str, path: Path) -> Path:
    """Reliability plot: predicted vs. observed unaided-recall rate per bin."""
    fig, ax = plt.subplots(figsize=(4.2, 4.2))
    ax.plot([0, 1], [0, 1], "--", color="#999999", lw=1, label="perfect calibration")
    xs = [r["mean_p"] for r in reliability_rows]
    ys = [r["rate"] for r in reliability_rows]
    sizes = [max(8, min(120, r["n"] / 20)) for r in reliability_rows]
    ax.plot(xs, ys, "-", color="#3b6ea5", lw=1.5)
    ax.scatter(xs, ys, s=sizes, color="#3b6ea5", zorder=3, label="model (size = cues)")
    ax.set(
        xlim=(0, 1), ylim=(0, 1), xlabel="predicted p(unaided)", ylabel="observed rate", title=title
    )
    ax.legend(loc="upper left", fontsize=8, frameon=False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def log_run(run, metrics: dict, weights: dict | None, figure: Path | None) -> None:
    """Metrics, the feature-weights table and the calibration plot for one run."""
    import wandb

    run.log(metrics)
    for key, value in metrics.items():
        run.summary[key] = value
    if weights:
        table = wandb.Table(
            columns=["feature", "weight"], data=[[k, float(v)] for k, v in weights.items()]
        )
        run.log({"feature_weights": table})
    if figure:
        run.log({"calibration": wandb.Image(str(figure))})


def log_model(run, model_dir: Path, name: str, metadata: dict, aliases: list[str]):
    """Upload a saved model directory as a W&B model artifact with the given aliases."""
    import wandb

    artifact = wandb.Artifact(name, type="model", metadata=metadata)
    artifact.add_dir(str(model_dir))
    return run.log_artifact(artifact, aliases=aliases)
