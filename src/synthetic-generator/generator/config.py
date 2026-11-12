"""The dataset config (configs/synthetic/*.yaml): size, diversity targets, hard-case rates,
validation thresholds and prices. Scaling a dataset means changing this file, not the code.

Weights are relative ({a: 3, b: 1} means a is three times as common as b); `targets()`
turns them into shares that sum to 1.
"""

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator

from generator.banks import CULTURES
from reminisce_common.storage import sha256_file

LIFE_PERIODS = ("childhood", "young_adult", "midlife", "recent")
STRUCTURES = ("multigenerational", "nuclear", "small", "single_uploader", "friends_only")
PROFILES = ("healthy_baseline", "mild_decline", "moderate_decline")
FORGETTING_RULES = ("exponential", "power_law", "retrograde_gradient")
DECADES = tuple(f"{y}s" for y in range(1930, 2010, 10))


class HardCases(BaseModel):
    """How often each labeled hard case appears (see docs/synthetic_data.md)."""

    same_event_rate: float = Field(ge=0, le=1)  # share of families
    conflict_rate: float = Field(ge=0, le=1)  # share of same-event pairs with one conflict
    alias_rate: float = Field(ge=0, le=1)  # share of families
    near_miss_rate: float = Field(ge=0, le=1)  # share of families
    sparse_rate: float = Field(ge=0, le=1)  # share of uploads


class Validation(BaseModel):
    """Thresholds for the quality checks in checks.py."""

    notes_words: tuple[int, int] = (25, 160)
    sparse_notes_words: tuple[int, int] = (3, 24)
    near_duplicate_threshold: float = 0.93
    max_repeated_5gram_share: float = 0.2
    # The template (mock) writer reuses sentences by design, so it gets its own, looser limit;
    # None means use the same limit as real text.
    max_repeated_5gram_share_template: float | None = None
    coverage_tolerance: float = 0.12
    # Below this many families the coverage and hard-case-rate checks report
    # "skipped: n too small": shares from a handful of families mean nothing.
    min_families_for_rates: int = 15


class Prices(BaseModel):
    """USD prices for the cost estimate. Check them against the provider's price page."""

    text_input_per_mtok: float
    text_output_per_mtok: float
    image_each: float
    tts_per_mchar: float


class GeneratorConfig(BaseModel):
    """One dataset's recipe."""

    dataset: str = Field(pattern=r"^[a-z0-9]+$")
    seed: int
    # Ages and the "recent" life period are computed as of this year, so re-running the
    # generator later gives the same output.
    reference_year: int = Field(ge=2000)
    families: int = Field(ge=1)
    memories_per_family: tuple[int, int]
    voice_note_rate: float = Field(ge=0, le=1)
    cultures: dict[str, float]
    non_us_home_rate: float = Field(ge=0, le=1)
    birth_decades: dict[str, float]
    structures: dict[str, float]
    life_periods: dict[str, float]
    themes: list[str]
    profiles: dict[str, float]
    forgetting_rules: dict[str, float]
    min_age_for_decline: int = 55
    hard_cases: HardCases
    max_retries: int = Field(default=2, ge=0)
    max_cost_usd: float = Field(ge=0)
    validation: Validation = Validation()
    prices: Prices

    @model_validator(mode="after")
    def known_keys(self) -> "GeneratorConfig":
        """Every key must be one the planner knows, so a typo fails before any work."""
        allowed = {
            "cultures": set(CULTURES),
            "birth_decades": set(DECADES),
            "structures": set(STRUCTURES),
            "life_periods": set(LIFE_PERIODS),
            "profiles": set(PROFILES),
            "forgetting_rules": set(FORGETTING_RULES),
        }
        for name, keys in allowed.items():
            unknown = set(getattr(self, name)) - keys
            if unknown:
                raise ValueError(f"{name}: unknown keys {sorted(unknown)}")
        from generator.phrases import THEMES  # avoid a cycle at import time

        unknown = set(self.themes) - set(THEMES)
        if unknown:
            raise ValueError(f"themes: unknown {sorted(unknown)}")
        low, high = self.memories_per_family
        if not 2 <= low <= high:
            raise ValueError("memories_per_family must be [low, high] with 2 <= low <= high")
        return self


def targets(weights: dict[str, float]) -> dict[str, float]:
    """Relative weights -> shares that sum to 1 (zero-weight keys dropped)."""
    total = sum(w for w in weights.values() if w > 0)
    return {k: w / total for k, w in weights.items() if w > 0}


def load_config(path: Path) -> GeneratorConfig:
    """Read and validate a YAML config."""
    return GeneratorConfig.model_validate(yaml.safe_load(path.read_text()))


def config_hash(path: Path) -> str:
    """First 12 hex of the config file's sha256, recorded in the report."""
    return sha256_file(path)[:12]
