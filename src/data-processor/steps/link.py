"""Event linking and conflict detection.

Two relatives often upload the same event. A new upload describes an *existing* event when
all four hold:

    same family                         (the candidate query is family-scoped)
    AND overlapping people              (at least one resolved person in common)
    AND cosine(draft chunk, event chunk) >= EVENT_MATCH_THRESHOLD   (default 0.94)
    AND compatible dates                (years within 2 of each other, or one unknown)

The 0.94 default was calibrated on the synthetic data (see docs/architecture.md): our
templated chunks make unrelated events of one family score up to ~0.92.

If so, the media is linked to that event instead of creating a duplicate. Then each new
verified fact is compared with the event's existing verified facts of the same field; if
they disagree (e.g. 1992 vs 1993), both are put in one conflict group. Conflicts are shown
to the family and never resolved automatically.
"""

from dataclasses import dataclass

from reminisce_common.dates import year_of
from reminisce_common.schemas import Fact
from steps.extract import supported_by

DATE_TOLERANCE_YEARS = 2
CONFLICT_FIELDS = ("date", "place")


@dataclass(frozen=True)
class EventCandidate:
    """An existing event returned by the vector search."""

    event_id: str
    similarity: float
    approx_date: str | None
    person_ids: frozenset[str]


@dataclass(frozen=True)
class ExistingFact:
    """A verified fact already stored on the candidate event."""

    id: str
    field: str
    value: str
    conflict_group: str | None


def dates_compatible(a: str | None, b: str | None) -> bool:
    """Unknown dates are compatible with anything; otherwise years within tolerance."""
    ya, yb = year_of(a), year_of(b)
    if ya is None or yb is None:
        return True
    return abs(ya - yb) <= DATE_TOLERANCE_YEARS


def choose_event(
    candidates: list[EventCandidate],
    person_ids: set[str],
    approx_date: str | None,
    threshold: float,
) -> EventCandidate | None:
    """Pick the most similar candidate that passes every rule, or None (pure)."""
    for cand in sorted(candidates, key=lambda c: c.similarity, reverse=True):
        if (
            cand.similarity >= threshold
            and person_ids & cand.person_ids
            and dates_compatible(approx_date, cand.approx_date)
        ):
            return cand
    return None


def disagrees(field: str, new_value: str, old_value: str) -> bool:
    """True if two verified values for the same field cannot both be right."""
    if field == "date":
        y_new, y_old = year_of(new_value), year_of(old_value)
        return y_new is not None and y_old is not None and y_new != y_old
    if field == "place":
        return not (supported_by(new_value, old_value) or supported_by(old_value, new_value))
    return False


def find_conflicts(
    new_facts: list[Fact], existing: list[ExistingFact]
) -> list[tuple[int, ExistingFact]]:
    """Pairs (index into new_facts, existing fact) that disagree (pure).

    Only verified facts in CONFLICT_FIELDS are compared; details and people from different
    relatives are additive, not contradictory.
    """
    pairs = []
    for i, fact in enumerate(new_facts):
        if not fact.verified or fact.field not in CONFLICT_FIELDS:
            continue
        for old in existing:
            if old.field == fact.field and disagrees(fact.field, fact.value, old.value):
                pairs.append((i, old))
    return pairs
