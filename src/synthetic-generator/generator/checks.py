"""Quality checks for a generated dataset: the "systematic validation" step.

Family-level checks run on each family as soon as it is written; a failing family is
rewritten with the problems fed back, up to `max_retries`, then dropped. Corpus-level checks
run once over the finished dataset.

| check             | level  | fails when |
|-------------------|--------|------------|
| schema            | family | family.json does not match SyntheticFamily |
| consistency       | family | the collector's own rules fail (reminisce_common.validation) |
| narrative         | family | notes too short/long, name nobody (unless sparse), caption = notes |
| life_period       | family | date outside its planned life period, or notes name another year |
| near_duplicates   | family | two memories read almost the same (unless labeled near-miss) |
| isolation         | both   | a truth field is in family.json, or truth files are in the dataset |
| content           | family | clinical wording, or a person's name in a photo prompt |
| template_collapse | corpus | too many 5-word phrases are shared across families |
| style_diversity   | corpus | note lengths barely vary, or terse personas write as much |
| coverage          | corpus | a share misses its config target by more than the tolerance |
| hard_cases        | corpus | a labeled hard case is not in the data, or fewer than configured |

Every check returns a list of problems; an empty list is a pass. Checks that need a minimum
sample report "skipped: n too small" instead of a misleading pass or fail.
"""

import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date
from itertools import combinations
from pathlib import Path

from pydantic import ValidationError

from generator.config import GeneratorConfig, targets
from generator.phrases import CLINICAL_TERMS
from generator.specs import FamilySpec, Labels, TruthSpec
from reminisce_common.dates import life_period, year_of
from reminisce_common.family_data import SyntheticFamily, collect_synthetic
from reminisce_common.validation import validate_family

FAMILY_CHECKS = (
    "schema",
    "consistency",
    "narrative",
    "life_period",
    "near_duplicates",
    "isolation",
    "content",
)
CORPUS_CHECKS = (
    "template_collapse",
    "style_diversity",
    "coverage",
    "hard_cases",
    "isolation_files",
)
TRUTH_FIELDS = {
    "profile",
    "severity",
    "decline_rate_per_month",
    "day_to_day_variability",
    "forgetting_rule",
    "forgetting_rule_note",
    "hint_benefit_per_level",
    "baseline_strength",
}
TRUTH_VALUES = {
    "healthy_baseline",
    "mild_decline",
    "moderate_decline",
    "power_law",
    "retrograde_gradient",
}
SKIPPED = "skipped: n too small"

Embedder = Callable[[list[str]], list[list[float]]]


def words(text: str) -> list[str]:
    """Lowercase word tokens."""
    return re.findall(r"[a-z0-9']+", text.lower())


def _name_forms(raw: SyntheticFamily) -> set[str]:
    """Every way a family member can be written: full name, first name, aliases."""
    forms = set()
    for p in raw.people:
        forms |= {p.name.lower(), p.name.split()[0].lower(), *(a.lower() for a in p.aliases)}
    return forms


def _contains_word(text: str, phrase: str) -> bool:
    return re.search(rf"\b{re.escape(phrase)}\b", text.lower()) is not None


def _has_term(text: str, term: str) -> bool:
    """Whole-word match; a trailing '*' matches any ending ('diagnos*' -> 'diagnosed')."""
    if term.endswith("*"):
        return re.search(rf"\b{re.escape(term[:-1])}\w*", text.lower()) is not None
    return _contains_word(text, term)


# Family-level checks


def check_family(
    data: dict,
    family_dir: Path,
    spec: FamilySpec,
    labels: Labels,
    config: GeneratorConfig,
    embed: Embedder,
    check_files: bool,
) -> dict[str, list[str]]:
    """Run every family-level check on one family.json; returns {check: problems}."""
    results = {name: [] for name in FAMILY_CHECKS}
    try:
        raw = SyntheticFamily.model_validate(data)
    except ValidationError as exc:
        results["schema"] = [f"{e['loc']}: {e['msg']}" for e in exc.errors()]
        return results
    ref = date(config.reference_year, 7, 1)
    collected = collect_synthetic(raw, family_dir, "generated")
    results["consistency"] = validate_family(collected, today=ref, check_files=check_files)
    results["narrative"] = narrative_problems(raw, labels, config)
    results["life_period"] = life_period_problems(raw, spec, labels, ref)
    results["near_duplicates"] = near_duplicate_problems(raw, labels, config, embed)
    results["isolation"] = isolation_problems(data)
    results["content"] = content_problems(raw)
    return results


def narrative_problems(raw: SyntheticFamily, labels: Labels, config: GeneratorConfig) -> list[str]:
    """Word counts, at least one named person, and a caption that adds something."""
    sparse = {(s.memory_key, s.upload): s.kind for s in labels.sparse_items}
    names = _name_forms(raw)
    problems = []
    for memory in raw.memories:
        for i, up in enumerate(memory.uploads):
            where = f"{memory.memory_key}[{i}]"
            kind = sparse.get((memory.memory_key, i))
            low, high = (
                config.validation.sparse_notes_words
                if kind == "short"
                else config.validation.notes_words
            )
            n = len(words(up.notes))
            if not low <= n <= high:
                problems.append(f"{where}: notes have {n} words (expected {low}-{high})")
            if kind is None and not any(_contains_word(up.notes, name) for name in names):
                problems.append(f"{where}: notes do not name any family member")
            cap, notes = " ".join(words(up.caption)), " ".join(words(up.notes))
            if cap and (cap == notes or (len(words(up.caption)) >= 5 and cap in notes)):
                problems.append(f"{where}: caption repeats the notes")
    return problems


def life_period_problems(
    raw: SyntheticFamily, spec: FamilySpec, labels: Labels, ref: date
) -> list[str]:
    """Each date falls in the planned life period, and the notes do not state another year."""
    birth = next(p.birth_year for p in raw.people if p.is_focal)
    planned = {m.memory_key: m.life_period for m in spec.memories}
    problems = []
    for memory in raw.memories:
        for i, up in enumerate(memory.uploads):
            if not up.approx_date:
                continue
            where = f"{memory.memory_key}[{i}]"
            period = life_period(up.approx_date, birth, ref)
            if period != planned.get(memory.memory_key):
                problems.append(
                    f"{where}: date {up.approx_date} is {period}, planned "
                    f"{planned.get(memory.memory_key)}"
                )
            year = year_of(up.approx_date)
            for stated in re.findall(r"\b(1[89]\d\d|20\d\d)\b", up.notes):
                if abs(int(stated) - year) > 1 and not up.approx_date.endswith("s"):
                    problems.append(f"{where}: notes say {stated} but the date is {up.approx_date}")
    return problems


def near_duplicate_problems(
    raw: SyntheticFamily, labels: Labels, config: GeneratorConfig, embed: Embedder
) -> list[str]:
    """Cosine similarity between the first upload of every pair of memories in the family.

    Pairs labeled near-miss are built to be similar and are exempt. Uploads within one memory
    (same-event pairs) are never compared.
    """
    memories = raw.memories
    if len(memories) < 2:
        return []
    vectors = embed([m.uploads[0].notes for m in memories])
    exempt = {frozenset(n.memory_keys) for n in labels.near_miss_pairs}
    problems = []
    for (a, va), (b, vb) in combinations(zip(memories, vectors, strict=True), 2):
        score = sum(x * y for x, y in zip(va, vb, strict=True))
        pair = frozenset((a.memory_key, b.memory_key))
        if score >= config.validation.near_duplicate_threshold and pair not in exempt:
            problems.append(
                f"{a.memory_key} and {b.memory_key} are near-duplicates (cosine {score:.3f})"
            )
    return problems


def _keys(value) -> set[str]:
    """Every dict key anywhere in a JSON value."""
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


def isolation_problems(data: dict) -> list[str]:
    """No ground-truth field name or truth value anywhere in family.json."""
    problems = [
        f"ground-truth field {k!r} in family.json" for k in sorted(_keys(data) & TRUTH_FIELDS)
    ]
    text = json.dumps(data).lower()
    problems += [
        f"ground-truth value {v!r} in family.json" for v in sorted(TRUTH_VALUES) if v in text
    ]
    return problems


def content_problems(raw: SyntheticFamily) -> list[str]:
    """No clinical or diagnostic wording; no person's name in a photo prompt."""
    names = _name_forms(raw)
    problems = []
    for memory in raw.memories:
        for i, up in enumerate(memory.uploads):
            where = f"{memory.memory_key}[{i}]"
            texts = [up.caption, up.notes, up.photo.prompt]
            if up.voice_note:
                texts.append(up.voice_note.script)
            for term in CLINICAL_TERMS:
                if any(_has_term(t, term) for t in texts):
                    problems.append(f"{where}: clinical wording {term!r}")
            named = sorted(n for n in names if _contains_word(up.photo.prompt, n))
            if named:
                problems.append(f"{where}: photo prompt names {', '.join(named)}")
    return problems


# Corpus-level checks


def repeated_5gram_share(notes_by_family: dict[str, list[str]]) -> float:
    """Share of distinct 5-word phrases (from notes) that occur in two or more families.

    Real families share a few phrases ("we all went to the"); a template-driven corpus shares
    many. A high share means the writer collapsed onto a template.
    """
    families_with: dict[tuple, set[str]] = defaultdict(set)
    for family_id, texts in notes_by_family.items():
        for text in texts:
            tokens = words(text)
            for i in range(len(tokens) - 4):
                families_with[tuple(tokens[i : i + 5])].add(family_id)
    if not families_with:
        return 0.0
    shared = sum(1 for fams in families_with.values() if len(fams) > 1)
    return shared / len(families_with)


def template_collapse_problems(
    notes_by_family: dict[str, list[str]], config: GeneratorConfig, writer: str = "llm"
) -> tuple[list[str], float]:
    """Fail when the repeated 5-gram share is above the limit for this writer."""
    share = repeated_5gram_share(notes_by_family)
    limit = config.validation.max_repeated_5gram_share
    if writer == "template" and config.validation.max_repeated_5gram_share_template is not None:
        limit = config.validation.max_repeated_5gram_share_template
    problems = [f"repeated 5-gram share {share:.3f} > {limit}"] if share > limit else []
    return problems, share


def style_metrics(notes: list[str], window: int = 100) -> dict:
    """Length and vocabulary of a group of notes.

    sttr is the standardized type-token ratio: distinct words / words in consecutive
    100-word windows of the pooled notes, averaged. Unlike a plain type-token ratio it does
    not fall just because a group has more text, so groups of different sizes compare fairly.
    """
    lengths = [len(words(n)) for n in notes]
    pooled = [w for n in notes for w in words(n)]
    windows = [pooled[i : i + window] for i in range(0, len(pooled) - window + 1, window)]
    mean = sum(lengths) / len(lengths) if lengths else 0.0
    sd = (sum((x - mean) ** 2 for x in lengths) / len(lengths)) ** 0.5 if lengths else 0.0
    return {
        "notes": len(notes),
        "mean_words": round(mean, 1),
        "sd_words": round(sd, 1),
        "length_cv": round(sd / mean, 3) if mean else 0.0,
        "sttr": round(sum(len(set(w)) / window for w in windows) / len(windows), 3)
        if windows
        else None,
    }


def style_diversity_problems(
    groups: dict[str, dict[str, list[str]]], n_families: int, config: GeneratorConfig
) -> tuple[list[str], dict]:
    """Do the notes vary in length, and do the verbosity personas show?

    `groups` is {axis: {value: notes}}, e.g. {"writer": {"anthropic": [...]},
    "verbosity": {"terse": [...]}}; "all" holds every non-sparse note. Fails when the overall
    length spread (coefficient of variation) is under `min_length_cv`, or when terse
    narrators write at least as much as expansive ones. Skipped for small n.
    """
    table = {
        axis: {value: style_metrics(notes) for value, notes in sorted(by_value.items())}
        for axis, by_value in groups.items()
    }
    if n_families < config.validation.min_families_for_rates:
        return [SKIPPED], table
    problems = []
    overall = table.get("all", {}).get("all")
    if overall and overall["length_cv"] < config.validation.min_length_cv:
        problems.append(
            f"note length spread (cv) {overall['length_cv']} < {config.validation.min_length_cv}"
        )
    verbosity = table.get("verbosity", {})
    if "terse" in verbosity and "expansive" in verbosity:
        terse, expansive = verbosity["terse"]["mean_words"], verbosity["expansive"]["mean_words"]
        if terse >= expansive:
            problems.append(f"terse notes ({terse} words) not shorter than expansive ({expansive})")
    return problems, table


def distribution(values: list[str]) -> dict[str, float]:
    """Realized shares, sorted by key."""
    counts = Counter(values)
    total = sum(counts.values()) or 1
    return {k: counts[k] / total for k in sorted(counts)}


def coverage_axes(
    specs: list[FamilySpec], truths: list[TruthSpec], config: GeneratorConfig
) -> dict[str, tuple[dict[str, float], dict[str, float]]]:
    """{axis: (target shares, realized shares)} for every diversity axis in the config."""
    memories = [m for s in specs for m in s.memories]
    style = {}
    if config.writer_mix:  # the planned writer; fallbacks are shown in the style table
        style["writer"] = (targets(config.writer_mix), distribution([s.writer for s in specs]))
    for trait, weights in sorted(config.personas.items()):
        values = [p[trait] for s in specs for p in s.personas.values()]
        style[f"persona_{trait}"] = (targets(weights), distribution(values))
    return style | {
        "culture": (targets(config.cultures), distribution([s.culture for s in specs])),
        "home": (
            targets({"us": 1 - config.non_us_home_rate, "abroad": config.non_us_home_rate}),
            distribution(["us" if s.home_is_us else "abroad" for s in specs]),
        ),
        "birth_decade": (
            targets(config.birth_decades),
            distribution([s.birth_decade for s in specs]),
        ),
        "structure": (targets(config.structures), distribution([s.structure for s in specs])),
        "life_period": (
            targets(config.life_periods),
            distribution([m.life_period for m in memories]),
        ),
        "theme": (
            targets({t: 1 for t in config.themes}),
            distribution([m.theme for m in memories]),
        ),
        "profiles": (targets(config.profiles), distribution([t.profile for t in truths])),
        "forgetting_rules": (
            targets(config.forgetting_rules),
            distribution([t.forgetting_rule for t in truths]),
        ),
    }


def coverage_problems(
    axes: dict[str, tuple[dict[str, float], dict[str, float]]], n: int, config: GeneratorConfig
) -> list[str]:
    """Each category within `coverage_tolerance` of its target share; skipped for small n."""
    if n < config.validation.min_families_for_rates:
        return [SKIPPED]
    tol = config.validation.coverage_tolerance
    problems = []
    for axis, (target, realized) in axes.items():
        for key in sorted(set(target) | set(realized)):
            gap = realized.get(key, 0.0) - target.get(key, 0.0)
            if abs(gap) > tol:
                problems.append(
                    f"{axis}={key}: realized {realized.get(key, 0):.2f} vs target "
                    f"{target.get(key, 0):.2f}"
                )
    return problems


def realized_hard_cases(
    families: dict[str, SyntheticFamily], labels: Labels
) -> tuple[dict, list[str]]:
    """Check every label against the written data; return verified counts and mismatches."""
    counts = Counter()
    problems = []

    def memory(fid: str, key: str):
        return next((m for m in families[fid].memories if m.memory_key == key), None)

    for lbl in labels.same_event_pairs:
        mem = memory(lbl.family_id, lbl.memory_key)
        ups = mem.uploads if mem else []
        ok = len(ups) >= 2 and ups[0].uploader != ups[1].uploader
        if ok and lbl.conflict_field == "year":
            ok = year_of(ups[0].approx_date) != year_of(ups[1].approx_date)
        if ok and lbl.conflict_field == "place":
            ok = ups[0].place != ups[1].place
        counts["same_event_pairs"] += ok
        counts["conflicts"] += ok and lbl.conflict_field is not None
        if not ok:
            problems.append(f"same-event label not realized: {lbl.family_id}/{lbl.memory_key}")
    for lbl in labels.aliases:
        fam = families[lbl.family_id]
        person = next((p for p in fam.people if p.name == lbl.person), None)
        mem = memory(lbl.family_id, lbl.memory_key)
        first = lbl.person.split()[0]
        named_elsewhere = any(
            first in up.people_mentioned for m in fam.memories for up in m.uploads
        )
        ok = bool(
            person
            and lbl.alias in person.aliases
            and mem
            and lbl.alias in mem.uploads[0].people_mentioned
            and named_elsewhere
        )
        counts["aliases"] += ok
        if not ok:
            problems.append(f"alias label not realized: {lbl.family_id}/{lbl.person}")
    for lbl in labels.near_miss_pairs:
        a, b = (memory(lbl.family_id, k) for k in lbl.memory_keys)
        ok = bool(
            a
            and b
            and a.uploads[0].place == b.uploads[0].place
            and set(a.uploads[0].people_mentioned) == set(b.uploads[0].people_mentioned)
            and year_of(a.uploads[0].approx_date) != year_of(b.uploads[0].approx_date)
        )
        counts["near_miss_pairs"] += ok
        if not ok:
            problems.append(f"near-miss label not realized: {lbl.family_id}/{lbl.memory_keys}")
    for lbl in labels.sparse_items:
        mem = memory(lbl.family_id, lbl.memory_key)
        up = mem.uploads[lbl.upload] if mem else None
        ok = up is not None and (
            (lbl.kind == "short" and len(words(up.notes)) <= 24)
            or (lbl.kind == "no_date" and not up.approx_date)
            or (lbl.kind == "no_people" and not up.people_mentioned)
        )
        counts["sparse_items"] += ok
        if not ok:
            problems.append(f"sparse label not realized: {lbl.family_id}/{lbl.memory_key}")
    return dict(counts), problems


def hard_case_targets(config: GeneratorConfig, n_families: int, n_uploads: int) -> dict[str, int]:
    """How many of each hard case the config asks for, given the final dataset size.

    Rounded down: a dropped family takes its planned hard cases with it, so 300 planned
    families with 90 same-event pairs can leave 89 in 299, and 89 meets "30% of 299".
    """
    rates = config.hard_cases
    same = int(rates.same_event_rate * n_families)
    return {
        "same_event_pairs": same,
        "conflicts": int(rates.conflict_rate * same),
        "aliases": int(rates.alias_rate * n_families),
        "near_miss_pairs": int(rates.near_miss_rate * n_families),
        "sparse_items": int(rates.sparse_rate * n_uploads),
    }


def hard_case_rate_problems(
    realized: dict, wanted: dict, n_families: int, config: GeneratorConfig
) -> list[str]:
    """Fewer realized hard cases than configured -> fail; skipped for small n."""
    if n_families < config.validation.min_families_for_rates:
        return [SKIPPED]
    return [
        f"{kind}: {realized.get(kind, 0)} realized, {count} configured"
        for kind, count in wanted.items()
        if realized.get(kind, 0) < count
    ]


def isolation_file_problems(out: Path, truth_out: Path) -> list[str]:
    """Ground truth lives outside the dataset folder and outside any `synthetic` folder."""
    problems = []
    resolved = truth_out.resolve()
    if "synthetic" in resolved.parts:
        problems.append(f"ground truth folder {truth_out} is under a synthetic/ folder")
    if resolved == out.resolve() or out.resolve() in resolved.parents:
        problems.append(f"ground truth folder {truth_out} is inside the dataset folder")
    for path in sorted(out.rglob("*.json")):
        try:
            keys = _keys(json.loads(path.read_text()))
        except json.JSONDecodeError:
            continue
        leaked = sorted(keys & TRUTH_FIELDS)
        if leaked:
            problems.append(f"{path.relative_to(out)} contains ground-truth fields {leaked}")
    return problems
