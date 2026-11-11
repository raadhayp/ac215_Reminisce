"""The fixed-hint static-RAG baseline: a 4-level hint ladder built only from verified facts.

This is the Milestone 3 evaluation baseline the adaptive session must beat. It never adapts:
every memory gets the same ladder shape, and memories are picked by a seeded round-robin.

    level 0  open prompt, no facts             "What comes to mind when you see this photo?"
    level 1  where                             "This was at Scarborough Beach."
    level 2  who                               "You were there with Joseph Russo."
    level 3  when + one detail (near-answer)   "It was July 1967. They split clam cakes."

Only verified (family-supplied) facts that are not part of a conflict are used, so a hint
can never present a model guess or a disputed detail as true. If a level's fact type is
missing, the next unused verified fact fills in.
"""

import hashlib
from datetime import date

MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
OPEN_PROMPT = "Take a look at this photo. What comes to mind?"


def usable(facts: list[dict]) -> list[dict]:
    """Verified, non-conflicting facts only."""
    return [f for f in facts if f["verified"] and f.get("conflict_group") is None]


def date_text(value: str) -> str:
    """'1967-07' -> 'July 1967', '1970-10-10' -> 'October 10, 1970', '1970s' -> 'the 1970s'."""
    try:
        if len(value) == 10:
            d = date.fromisoformat(value)
            return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"
        if len(value) == 7:
            year, month = value.split("-")
            return f"{MONTHS[int(month) - 1]} {year}"
    except (ValueError, IndexError):
        return value
    return f"the {value}" if value.endswith("s") else value


def _sentence(fact: dict) -> str:
    """One verified fact as a short hint sentence."""
    value = fact["value"].rstrip(".")
    if fact["field"] == "place":
        return f"This was at {value}."
    if fact["field"] == "date":
        return f"It was {date_text(value)}."
    if fact["field"] == "person":
        return f"{value} was there."
    return f"{value[:1].upper()}{value[1:]}."


def build_hint_ladder(facts: list[dict], focal_name: str | None = None) -> list[dict]:
    """Four hints, level 0 to 3, from verified facts (pure; deterministic for given input)."""
    pool = usable(facts)
    people = sorted({f["value"] for f in pool if f["field"] == "person"} - {focal_name})
    by_field = {
        k: sorted((f for f in pool if f["field"] == k), key=_hint_order)
        for k in ("place", "date", "detail")
    }
    spare = by_field["detail"][1:] + by_field["place"][1:] + by_field["date"][1:]

    def take_spare() -> str | None:
        return _sentence(spare.pop(0)) if spare else None

    level1 = _sentence(by_field["place"][0]) if by_field["place"] else take_spare()
    level2 = f"You were there with {_join(people)}." if people else take_spare()
    parts = [
        _sentence(by_field["date"][0]) if by_field["date"] else None,
        _sentence(by_field["detail"][0]) if by_field["detail"] else None,
    ]
    level3 = " ".join(p for p in parts if p) or take_spare()
    texts = [OPEN_PROMPT, level1, level2, level3]
    ladder, last = [], OPEN_PROMPT
    for level, text in enumerate(texts):
        last = text or last  # with very few facts a level repeats the previous hint
        ladder.append({"level": level, "text": last})
    return ladder


# Details are written by relatives ("Dad drove us home"); prefer ones that read naturally
# when spoken to the focal person, i.e. without first-person or kinship words.
PERSPECTIVE_WORDS = {"i", "me", "my", "we", "us", "our", "mom", "dad", "mum", "grandma", "grandpa"}


def _hint_order(fact: dict) -> tuple[int, str]:
    words = {w.strip(".,!?'\"").lower() for w in fact["value"].split()}
    return (1 if words & PERSPECTIVE_WORDS else 0, fact["value"])


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" and {names[-1]}"


def round_robin_order(event_ids: list[str], seed: int, family_id: str) -> list[str]:
    """A fixed, seeded shuffle of the family's events (same seed -> same order)."""

    def key(event_id: str) -> str:
        return hashlib.sha256(f"{seed}:{family_id}:{event_id}".encode()).hexdigest()

    return sorted(event_ids, key=key)
