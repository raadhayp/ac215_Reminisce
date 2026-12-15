"""Settings for every service, read from environment variables.

Nothing here has a default that points at a real host, port, bucket or model. In Docker
the values come from .env.example/.env via docker-compose; on Cloud Run they come from
the service's environment (src/deployment/scripts/deploy.sh). Fields without a default must
be set, so a missing variable fails fast at startup with a clear pydantic error.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration, one field per environment variable (case-insensitive)."""

    model_config = SettingsConfigDict(extra="ignore")

    postgres_user: str
    postgres_password: str
    postgres_db: str
    postgres_host: str
    postgres_port: int

    mock_models: bool = True
    openai_api_key: str = ""
    transcribe_model: str
    vlm_model: str
    extraction_model: str
    embedding_model: str

    event_match_threshold: float = 0.94
    # Pairs at or above this similarity (with a shared person) that were not linked are logged
    # to duplicate_candidates for a family to decide. Chosen from data: see
    # docs/examples/threshold_calibration.md.
    duplicate_candidate_min: float = 0.92
    # Two photos whose 64-bit perceptual hashes differ in at most this many bits are the same
    # picture (re-saved, resized or re-scanned).
    phash_max_distance: int = 6
    # Two photos of one family are flagged for review (a possible swap) when their voice notes
    # + notes fit each other's photos better than their own by more than this (summed cosine).
    # Chosen from the seed and pilot scores (scripts/media_mismatch_report.py).
    media_mismatch_margin: float = 0.02
    baseline_seed: int = 42

    # Paths (inside the container, or on the host for tests)
    synthetic_dir: Path
    # Comma-separated synthetic sets the collector loads: "seed" (the hand-built families in
    # git) and/or "generated" (datasets from the synthetic-generator, tracked by DVC).
    synthetic_sets: str = "seed"
    generated_dir: Path
    real_dir: Path
    real_dvc_file: Path
    cache_dir: Path
    upload_dir: Path
    log_dir: Path
    log_level: str = "INFO"

    storage_backend: Literal["local", "gcs"] = "local"
    gcs_bucket: str = ""

    processor_url: str = ""
    # Cloud Run only: the processor's URL as the audience of the Google ID token the API sends
    # (the processor is private). Empty locally: no token is fetched.
    processor_audience: str = ""
    # An item left `processing` for longer than this is assumed abandoned (crash, restart) and
    # is queued again; a younger one may still be in the hands of another processor instance.
    processing_lease_minutes: float = 15.0
    # The processor service drains pending uploads before it listens. Off on Cloud Run, where
    # the data-processor-batch job does that work and a large backlog would make the new
    # revision miss its startup probe.
    startup_batch: bool = True

    # Adaptive session (api-service -> recall-service).
    recall_service_url: str = ""  # empty: adaptive next-cue always falls back to the baseline
    recall_timeout_s: float = 2.0
    # How the adaptive policy picks the start hint level: "zero" (always the open prompt; the
    # model only picks the memory) or "spec" (start level from predicted p). "zero" is the
    # default since the policy comparison (post-hoc; see docs/history/decisions_m3.md).
    adaptive_start_levels: Literal["spec", "zero"] = "zero"
    # Public cloud demo: writes to the demo (seed and synthetic) families are refused (403);
    # sessions and Ask still work. Members of a private family may write to it (deps.py).
    public_demo: bool = False
    # With PUBLIC_DEMO=true, uploads are refused even for members of a private family unless
    # this is true: signup is open, so a stranger could otherwise store real people's photos
    # in the cloud (api-service uploads.py).
    public_demo_uploads: bool = False
    # Session cookie only over HTTPS (true in the cloud, where the app is served over HTTPS;
    # false for http://localhost).
    session_cookie_secure: bool = False

    # Ask (grounded chat, api-service chat.py). Empty CHAT_MODEL: never call a model, only
    # replay recorded answers or use the template. The score floor was calibrated on the seed
    # families (docs/api.md, "Score floor calibration").
    chat_model: str = ""
    chat_top_k: int = 5
    chat_min_score: float = 0.62
    # With PUBLIC_DEMO=true, live Ask calls per UTC day (per api-service process), because
    # anyone can ask and each call costs money. 0: the public demo never calls a model.
    public_demo_chat_daily_limit: int = 0

    git_commit: str = "unknown"

    def synthetic_set_names(self) -> set[str]:
        """SYNTHETIC_SETS as a set; rejects unknown names so a typo fails at startup."""
        names = {n.strip() for n in self.synthetic_sets.split(",") if n.strip()}
        unknown = names - {"seed", "generated"}
        if unknown:
            raise ValueError(f"SYNTHETIC_SETS has unknown sets: {sorted(unknown)}")
        return names

    def conninfo(self) -> str:
        """psycopg connection string built from the POSTGRES_* variables."""
        return (
            f"host={self.postgres_host} port={self.postgres_port} dbname={self.postgres_db} "
            f"user={self.postgres_user} password={self.postgres_password}"
        )

    def model_versions(self) -> dict[str, str]:
        """The model IDs this run uses, recorded in pipeline_runs.models."""
        return {
            "transcribe": self.transcribe_model,
            "vlm": self.vlm_model,
            "extraction": self.extraction_model,
            "embedding": self.embedding_model,
            "mock_models": str(self.mock_models).lower(),
        }


@lru_cache
def get_settings() -> Settings:
    """Read the environment once per process and reuse the result."""
    return Settings()
