"""Simulated patients: one per synthetic family, built from its family.json + hidden ground truth.

This module and the evaluator are the only code allowed to read ground truth
(`data/ground_truth/`). The patient's hidden parameters drive the simulated outcomes; the
recall model only ever sees the outcomes, never the parameters.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from reminisce_common.features import MemoryInfo, memory_infos_from_family

FORGETTING_RULES = ("exponential", "power_law", "retrograde_gradient")


@dataclass(frozen=True)
class Patient:
    """Hidden ground truth for one family's focal person, plus the memories they can be cued on."""

    family_id: str
    profile: str
    severity: float
    decline_rate_per_month: float
    day_to_day_variability: float
    forgetting_rule: str
    hint_benefit_per_level: float
    baseline_strength: dict[str, float]  # memory_key -> 0..1
    memories: tuple[MemoryInfo, ...]


def load_patient(family_file: Path, truth_file: Path) -> Patient:
    """Join one family.json with its ground-truth file (memory keys must match)."""
    family = json.loads(family_file.read_text())
    truth = json.loads(truth_file.read_text())
    if truth["forgetting_rule"] not in FORGETTING_RULES:
        raise ValueError(f"{truth_file}: unknown forgetting rule {truth['forgetting_rule']!r}")
    memories = tuple(memory_infos_from_family(family))
    strengths = {k: float(v["baseline_strength"]) for k, v in truth["memories"].items()}
    missing = {m.memory_id for m in memories} - set(strengths)
    if missing:
        raise ValueError(f"{truth_file}: no baseline_strength for {sorted(missing)}")
    return Patient(
        family_id=family["family_id"],
        profile=truth["profile"],
        severity=float(truth["severity"]),
        decline_rate_per_month=float(truth["decline_rate_per_month"]),
        day_to_day_variability=float(truth["day_to_day_variability"]),
        forgetting_rule=truth["forgetting_rule"],
        hint_benefit_per_level=float(truth["hint_benefit_per_level"]),
        baseline_strength=strengths,
        memories=memories,
    )


def load_patients(synthetic_dir: Path, truth_dir: Path, generated: list[str]) -> list[Patient]:
    """Every seed family (synthetic_dir/families) plus each named generated dataset.

    Ground truth sits at truth_dir/<family>.json for seed families and
    truth_dir/generated/<dataset>/<family>.json for generated ones.
    """
    pairs = [
        (f, truth_dir / f"{f.parent.name}.json")
        for f in sorted((synthetic_dir / "families").glob("*/family.json"))
    ]
    for name in generated:
        base = synthetic_dir / "generated" / name / "families"
        pairs += [
            (f, truth_dir / "generated" / name / f"{f.parent.name}.json")
            for f in sorted(base.glob("*/family.json"))
        ]
    return [load_patient(family, truth) for family, truth in pairs]


def inputs_hash(synthetic_dir: Path, truth_dir: Path, generated: list[str]) -> str:
    """Short sha256 over every family.json and ground-truth file the simulator reads."""
    files = sorted((synthetic_dir / "families").glob("*/family.json"))
    files += sorted(truth_dir.glob("*.json"))  # every truth file, whatever the family is called
    for name in generated:
        files += sorted((synthetic_dir / "generated" / name / "families").glob("*/family.json"))
        files += sorted((truth_dir / "generated" / name).glob("*.json"))
    digest = hashlib.sha256()
    for f in files:
        digest.update(f.name.encode() + hashlib.sha256(f.read_bytes()).digest())
    return digest.hexdigest()[:8]
