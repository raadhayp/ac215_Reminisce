"""Step 4, truth: the hidden simulated-person settings for each family.

Same format as data/ground_truth/<family>.json for the seed families. Written only to the
ground-truth folder (data/ground_truth/generated/<dataset>/), which no service mounts.

baseline_strength (how well a memory is held at the start, 0-1) depends on:
- emotional weight: weightier memories are held better (+0.06 per point above 3);
- memory age: for `retrograde_gradient` (Ribot's law) older memories are held better and
  recent ones worse; for the other rules older memories are slightly weaker;
- severity of the profile: lowers every memory;
- seeded noise (sd 0.05), so no two memories are exactly alike.
"""

import json
from pathlib import Path

from generator.config import GeneratorConfig
from generator.plan import reference_day
from generator.sampling import rng_for
from generator.specs import TruthSpec
from reminisce_common.dates import year_of

PROFILE_RANGES = {
    # profile: (severity range, monthly decline range)
    "healthy_baseline": ((0.0, 0.1), (0.0, 0.002)),
    "mild_decline": ((0.25, 0.45), (0.005, 0.01)),
    "moderate_decline": ((0.5, 0.7), (0.01, 0.02)),
}
RULE_NOTES = {
    "exponential": "Exponential forgetting (matches the recall model's assumption).",
    "power_law": "Retention falls as a power law of time since last review, not the "
    "exponential half-life the recall model assumes.",
    "retrograde_gradient": "Ribot's law: recent memories are lost first and remote memories "
    "are preserved, which an age-of-memory-blind model will not expect.",
}


def family_truth(family: dict, truth: TruthSpec, config: GeneratorConfig) -> dict:
    """The ground-truth record for one written family."""
    rng = rng_for(config.seed, "truth", family["family_id"])
    ref = reference_day(config)
    birth = next(p["birth_year"] for p in family["people"] if p["is_focal"])
    (sev_lo, sev_hi), (dec_lo, dec_hi) = PROFILE_RANGES[truth.profile]
    severity = round(rng.uniform(sev_lo, sev_hi), 2)
    memories = {}
    for memory in family["memories"]:
        first = memory["uploads"][0]
        year = year_of(first["approx_date"])
        # 0 = this year, 1 = the year the focal person was born; undated -> the middle.
        remoteness = (ref.year - year) / max(ref.year - birth, 1) if year else 0.5
        age_effect = (
            0.25 * (remoteness - 0.5)
            if truth.forgetting_rule == "retrograde_gradient"
            else -0.1 * (remoteness - 0.5)
        )
        strength = (
            0.75
            + 0.06 * (first["emotional_weight"] - 3)
            + age_effect
            - 0.35 * severity
            + rng.gauss(0, 0.05)
        )
        memories[memory["memory_key"]] = {
            "baseline_strength": round(min(max(strength, 0.05), 0.98), 2)
        }
    return {
        "_warning": "Hidden evaluation truth for simulated people. Never read by data-processor "
        "or api-service; never mounted into their containers.",
        "family_id": family["family_id"],
        "focal_person": family["focal_person"],
        "profile": truth.profile,
        "severity": severity,
        "decline_rate_per_month": round(rng.uniform(dec_lo, dec_hi), 4),
        "day_to_day_variability": round(rng.uniform(0.05, 0.15), 2),
        "forgetting_rule": truth.forgetting_rule,
        "forgetting_rule_note": RULE_NOTES[truth.forgetting_rule],
        "hint_benefit_per_level": round(rng.uniform(0.1, 0.2), 2),
        "memories": memories,
    }


def write_truth(
    out: Path, truth_out: Path, truths: list[TruthSpec], config: GeneratorConfig
) -> int:
    """Write <truth_out>/<family_id>.json for every family that was written; returns the count."""
    by_id = {t.family_id: t for t in truths}
    written = 0
    for family_file in sorted((out / "families").glob("*/family.json")):
        family = json.loads(family_file.read_text())
        record = family_truth(family, by_id[family["family_id"]], config)
        (truth_out / f"{family['family_id']}.json").write_text(json.dumps(record, indent=2) + "\n")
        written += 1
    for stale in truth_out.glob("gen-*.json"):
        if not (out / "families" / stale.stem / "family.json").exists():
            stale.unlink()
    return written
