"""Recall-model features: one function builds them, for training and for serving.

`build_features(memory, history, now_day, ref_year)` turns what we know about one memory
(a `MemoryInfo`) and its past recall attempts into a flat dict of numbers. The trainer calls it
on simulated sessions; the API calls it on the memory graph and `recall_attempts`. Because both
go through this one function, the model sees the same features at serving time as in training
(no train/serve skew).

`MemoryInfo` has two builders that must agree on the seed families (a parity test checks it):
- `memory_infos_from_family(family)`: from a dataset `family.json` (training, simulator)
- `memory_infos_from_graph(conn, family_id)`: from Postgres (serving)

Every feature, in one sentence each:
- sqrt_unaided / sqrt_hinted / sqrt_missed: square root of how many past cues of this memory
  ended unaided / with hints / missed (sqrt as in Duolingo's half-life regression).
- log_delta_days: log(1 + days since the last cue); HLR uses the raw delta itself instead.
- last_hint_level: the hint level the last cue ended at (0 if never cued).
- memory_age_decades: how long ago the memory happened, in decades.
- lp_childhood / lp_young_adult / lp_midlife / lp_recent: one-hot life period of the memory.
- emotional_weight: the family's 1-5 rating, centred (0 = neutral, 3).
- sqrt_verified_facts: square root of the number of verified dates, places and people.
- has_conflict: 1 if two family members disagree about a date or place.
- n_people: how many people the family named in the memory.
- has_voice_note: 1 if a family member recorded a voice note for it.
- connectivity: how many other memories in the family share at least one person with it.
- bias: always 1 (lets linear models learn a base rate).
"""

import datetime as dt
import math
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from reminisce_common import names
from reminisce_common.dates import life_period, year_of

LIFE_PERIODS = ("childhood", "young_adult", "midlife", "recent")
# Days assumed since the last review for a memory that has never been cued. The true value
# (when the person last thought about it) is unknown to the system, so it is a fixed constant.
FIRST_CUE_DELTA_DAYS = 30.0
# Life period depends on "today" (recent = last 10 years). A fixed reference date keeps the
# simulated dataset reproducible.
REF_DATE = dt.date(2026, 1, 1)

FEATURE_GROUPS: dict[str, tuple[str, ...]] = {
    "counts": ("bias", "sqrt_unaided", "sqrt_hinted", "sqrt_missed"),
    "memory": (
        "memory_age_decades",
        *(f"lp_{p}" for p in LIFE_PERIODS),
        "emotional_weight",
        "sqrt_verified_facts",
        "has_conflict",
        "n_people",
        "has_voice_note",
    ),
    "graph": ("connectivity",),
    "hints": ("last_hint_level",),
}
# Feature sets for experiment E2, each adding one group to the previous one.
FEATURE_SETS: dict[str, tuple[str, ...]] = {
    "counts": FEATURE_GROUPS["counts"],
    "counts+memory": FEATURE_GROUPS["counts"] + FEATURE_GROUPS["memory"],
    "counts+memory+graph": FEATURE_GROUPS["counts"]
    + FEATURE_GROUPS["memory"]
    + FEATURE_GROUPS["graph"],
    "full": FEATURE_GROUPS["counts"]
    + FEATURE_GROUPS["memory"]
    + FEATURE_GROUPS["graph"]
    + FEATURE_GROUPS["hints"],
}
ALL_FEATURES: tuple[str, ...] = FEATURE_SETS["full"]
# Not a model input for HLR (it is the "delta" in p = 2^(-delta/h)); other models get its log.
DELTA = "delta_days"


@dataclass(frozen=True)
class MemoryInfo:
    """What the system knows about one memory, independent of recall history."""

    memory_id: str
    family_id: str
    year: int | None
    life_period: str
    emotional_weight: int | None
    verified_fact_count: int
    has_conflict: bool
    n_people: int
    has_voice_note: bool
    connectivity: int = 0
    people: frozenset[str] = field(default_factory=frozenset, compare=False)


@dataclass(frozen=True)
class Attempt:
    """One past cue: which memory, when (in days), and how it ended."""

    memory_id: str
    day: float
    hint_level: int
    outcome: str | None


def connectivity(people_by_memory: dict[str, Iterable[str]]) -> dict[str, int]:
    """For each memory, the number of *other* memories sharing at least one person."""
    sets = {m: set(p) for m, p in people_by_memory.items()}
    return {m: sum(1 for o, ps in sets.items() if o != m and ps & mine) for m, mine in sets.items()}


def build_features(
    memory: MemoryInfo, history: Iterable[Attempt], now_day: float, ref_year: int
) -> dict[str, float]:
    """The feature dict for one memory at time `now_day` (only attempts before now count).

    `history` may contain other memories' attempts; they are ignored. `ref_year` is the
    calendar year of `now_day`, used for the memory's age.
    """
    past = sorted(
        (a for a in history if a.memory_id == memory.memory_id and a.day < now_day),
        key=lambda a: a.day,
    )
    counts = {"unaided": 0, "hinted": 0, "missed": 0}
    for a in past:
        counts["missed" if a.outcome in ("missed", "incorrect", None) else a.outcome] += 1
    delta = now_day - past[-1].day if past else FIRST_CUE_DELTA_DAYS
    age = (ref_year - memory.year) / 10 if memory.year is not None else 0.0
    feats = {
        "bias": 1.0,
        "sqrt_unaided": math.sqrt(counts["unaided"]),
        "sqrt_hinted": math.sqrt(counts["hinted"]),
        "sqrt_missed": math.sqrt(counts["missed"]),
        "log_delta_days": math.log1p(max(delta, 0.0)),
        "last_hint_level": float(past[-1].hint_level) if past else 0.0,
        "memory_age_decades": max(age, 0.0),
        **{f"lp_{p}": float(memory.life_period == p) for p in LIFE_PERIODS},
        "emotional_weight": (memory.emotional_weight - 3) / 2 if memory.emotional_weight else 0.0,
        "sqrt_verified_facts": math.sqrt(memory.verified_fact_count),
        "has_conflict": float(memory.has_conflict),
        "n_people": float(memory.n_people),
        "has_voice_note": float(memory.has_voice_note),
        "connectivity": float(memory.connectivity),
        DELTA: max(delta, 1e-3),
    }
    return feats


def model_columns(feature_set: str) -> tuple[str, ...]:
    """Feature columns for a named feature set, plus log delta for non-HLR models."""
    return (*FEATURE_SETS[feature_set], "log_delta_days")


# --- MemoryInfo from a dataset family.json ------------------------------------------------


def _norm(value: str) -> str:
    """Case- and space-insensitive form of a fact value, for counting distinct facts."""
    return " ".join(value.lower().split())


def memory_infos_from_family(family: dict) -> list[MemoryInfo]:
    """One MemoryInfo per memory in a dataset family.json, matching what the graph stores.

    Verified facts are the family's structured fields (date, place, people), which the
    processor always stores as verified. Names are resolved with the processor's own rules
    (reminisce_common.names), in upload order, so "Ben" and "Benjamin Marsh" are one person.
    """
    resolver = _Resolver(family["people"])
    focal = next(p for p in family["people"] if p.get("is_focal"))
    raw: dict[str, dict] = {}
    for memory in family["memories"]:
        uploads = memory["uploads"]
        dates = {_norm(u["approx_date"]) for u in uploads if u.get("approx_date")}
        places = {_norm(u["place"]) for u in uploads if u.get("place")}
        mentions = [n for u in uploads for n in u.get("people_mentioned", [])]
        named = {name for name in map(resolver.resolve, mentions) if name}
        first_date = next((u["approx_date"] for u in uploads if u.get("approx_date")), None)
        weights = [u["emotional_weight"] for u in uploads if u.get("emotional_weight")]
        raw[memory["memory_key"]] = {
            "year": year_of(first_date),
            "life_period": life_period(first_date, focal.get("birth_year"), REF_DATE),
            "emotional_weight": max(weights) if weights else None,
            "facts": len(dates) + len(places) + len(named),
            "conflict": len(dates) > 1 or len(places) > 1,
            "people": frozenset(named - {focal["name"]}),
            "voice": any(u.get("voice_note") for u in uploads),
        }
    links = connectivity({k: v["people"] for k, v in raw.items()})
    return [
        MemoryInfo(
            memory_id=key,
            family_id=family["family_id"],
            year=v["year"],
            life_period=v["life_period"],
            emotional_weight=v["emotional_weight"],
            verified_fact_count=v["facts"],
            has_conflict=v["conflict"],
            n_people=len(v["people"]),
            has_voice_note=v["voice"],
            connectivity=links[key],
            people=v["people"],
        )
        for key, v in raw.items()
    ]


class _Resolver:
    """The processor's name resolution, replayed in memory (no database).

    Like the processor, an unmatched name becomes a new person, a non-exact match is
    remembered as an alias, and a bare kinship word ("Mom") is skipped.
    """

    def __init__(self, people: list[dict]):
        self.people = [
            names.Candidate(p["name"], p["name"], tuple(p.get("aliases", [])), p["relationship"])
            for p in people
        ]

    def resolve(self, mention: str) -> str | None:
        """Canonical name for a mention, or None for a kinship-only word."""
        result = names.resolve(mention, self.people)
        if result.person_id:
            if result.rule != "exact":
                self.people = [
                    replace(p, aliases=(*p.aliases, mention.strip()))
                    if p.id == result.person_id
                    else p
                    for p in self.people
                ]
            return result.person_id
        if result.rule == "kinship_only":
            return None
        name = names.display_name(mention)
        if all(p.canonical_name != name for p in self.people):
            self.people.append(names.Candidate(name, name))
        return name


# --- MemoryInfo from the memory graph ------------------------------------------------------

GRAPH_SQL = """
SELECT e.id::text AS memory_id, e.approx_date, e.life_period, e.emotional_weight,
       (SELECT count(*) FROM facts f WHERE f.event_id = e.id AND f.verified
          AND f.field IN ('date', 'place', 'person')) AS verified_facts,
       EXISTS (SELECT 1 FROM facts f WHERE f.event_id = e.id AND f.verified
          AND f.conflict_group IS NOT NULL AND f.field IN ('date', 'place')) AS has_conflict,
       ARRAY(SELECT p.canonical_name FROM event_people ep JOIN people p ON p.id = ep.person_id
             WHERE ep.event_id = e.id AND NOT p.is_focal ORDER BY 1) AS people,
       EXISTS (SELECT 1 FROM event_media em JOIN media_items m ON m.id = em.media_item_id
               WHERE em.event_id = e.id AND m.kind = 'audio') AS has_voice,
       (SELECT min(m.family_notes->>'external_ref') FROM event_media em
          JOIN media_items m ON m.id = em.media_item_id WHERE em.event_id = e.id) AS external_ref
FROM memory_events e
WHERE e.family_id = %(family_id)s
ORDER BY e.id
"""


def memory_infos_from_graph(conn, family_id: str) -> list[MemoryInfo]:
    """One MemoryInfo per memory event of one family, read from Postgres (family-scoped)."""
    from reminisce_common import db  # imported here so pure-feature users need no psycopg

    rows = db.fetch_all(conn, GRAPH_SQL, family_id=family_id)
    conn_map = connectivity({r["memory_id"]: r["people"] for r in rows})
    return [
        MemoryInfo(
            memory_id=r["memory_id"],
            family_id=family_id,
            year=year_of(r["approx_date"]),
            life_period=r["life_period"],
            emotional_weight=r["emotional_weight"],
            verified_fact_count=int(r["verified_facts"]),
            has_conflict=bool(r["has_conflict"]),
            n_people=len(r["people"]),
            has_voice_note=bool(r["has_voice"]),
            connectivity=conn_map[r["memory_id"]],
            people=frozenset(r["people"]),
        )
        for r in rows
    ]


def external_refs(conn, family_id: str) -> dict[str, str]:
    """memory event id -> dataset memory_key (external_ref), for joining graph and dataset."""
    from reminisce_common import db

    rows = db.fetch_all(conn, GRAPH_SQL, family_id=family_id)
    return {r["memory_id"]: r["external_ref"] for r in rows if r["external_ref"]}
