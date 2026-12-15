"""Stack settings for the GKE deployment, read once from Pulumi config.

Every value has the same default as the Cloud Run scripts (src/deployment/config.env.example),
so both deployments run the same images against the same Cloud SQL database and bucket. Set a
value with `pulumi config set <key> <value>`. The image tag comes from IMAGE_TAG (the commit,
set by k8s.sh), so a deploy does not edit the committed stack file.
"""

import os
from dataclasses import dataclass

import pulumi


@dataclass(frozen=True)
class Settings:
    """Everything the cluster and the workloads need; nothing secret."""

    project: str
    region: str
    zone: str
    bucket: str
    image_tag: str
    # GKE
    cluster_name: str
    machine_type: str
    min_nodes: int
    max_nodes: int
    namespace: str
    # Shared with the Cloud Run deployment
    ar_repo: str
    sql_instance: str
    db_name: str
    db_user: str
    run_sa: str
    runtime_prefix: str
    synthetic_sets: str
    public_demo: bool
    mock_models: bool
    adaptive_start_levels: str
    embedding_model: str
    transcribe_model: str
    vlm_model: str
    extraction_model: str
    chat_model: str
    # Live Ask answers a day on the public site; above 0 needs the secret openai-api-key.
    chat_daily_limit: int
    # Replicas per Deployment at deploy time; `kubectl scale` changes them by hand.
    replicas: dict

    @property
    def registry(self) -> str:
        """Artifact Registry path the images are pushed to (deploy.sh build)."""
        return f"{self.region}-docker.pkg.dev/{self.project}/{self.ar_repo}"

    @property
    def sql_connection(self) -> str:
        """Cloud SQL connection name for the Auth Proxy: project:region:instance."""
        return f"{self.project}:{self.region}:{self.sql_instance}"

    @property
    def run_sa_email(self) -> str:
        """The Google service account the pods act as (Workload Identity)."""
        return f"{self.run_sa}@{self.project}.iam.gserviceaccount.com"

    def image(self, name: str) -> str:
        """Full image reference for one service at this deploy's tag."""
        return f"{self.registry}/{name}:{self.image_tag}"


def _require_env(name: str) -> str:
    """An environment variable that must be set (k8s.sh sets IMAGE_TAG to the commit)."""
    value = os.environ.get(name, "")
    if not value:
        raise ValueError(f"set {name} (or the imageTag config) to the image tag to deploy")
    return value


DEFAULT_REPLICAS = {"frontend": 1, "api-service": 1, "recall-service": 1, "data-processor": 1}


def load() -> Settings:
    """Read the stack config (gcp:* for project/region/zone, reminisce:* for the rest)."""
    gcp = pulumi.Config("gcp")
    cfg = pulumi.Config()
    replicas = {**DEFAULT_REPLICAS, **(cfg.get_object("replicas") or {})}
    return Settings(
        project=gcp.require("project"),
        region=gcp.get("region") or "us-east1",
        zone=gcp.get("zone") or "us-east1-b",
        bucket=cfg.require("bucket"),
        image_tag=cfg.get("imageTag") or _require_env("IMAGE_TAG"),
        cluster_name=cfg.get("clusterName") or "reminisce",
        machine_type=cfg.get("machineType") or "e2-standard-2",
        min_nodes=cfg.get_int("minNodes") or 1,
        max_nodes=cfg.get_int("maxNodes") or 3,
        namespace=cfg.get("namespace") or "reminisce",
        ar_repo=cfg.get("arRepo") or "reminisce",
        sql_instance=cfg.get("sqlInstance") or "reminisce-pg",
        db_name=cfg.get("dbName") or "reminisce",
        db_user=cfg.get("dbUser") or "reminisce",
        run_sa=cfg.get("runSa") or "reminisce-run",
        runtime_prefix=cfg.get("runtimePrefix") or "runtime",
        synthetic_sets=cfg.get("syntheticSets") or "seed,generated",
        public_demo=cfg.get_bool("publicDemo") is not False,
        mock_models=cfg.get_bool("mockModels") is not False,
        adaptive_start_levels=cfg.get("adaptiveStartLevels") or "zero",
        embedding_model=cfg.get("embeddingModel") or "BAAI/bge-small-en-v1.5",
        transcribe_model=cfg.get("transcribeModel") or "whisper-1",
        vlm_model=cfg.get("vlmModel") or "gpt-6.1-terra",
        extraction_model=cfg.get("extractionModel") or "gpt-6.1-terra",
        chat_model=cfg.get("chatModel") or "gpt-6.1-terra",
        chat_daily_limit=cfg.get_int("chatDailyLimit") or 0,
        replicas=replicas,
    )
