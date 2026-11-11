"""Event linking and conflict detection.

Two relatives often upload the same event. A new upload describes an *existing* event when
all four hold:

    same family                         (the candidate query is family-scoped)
    AND overlapping people              (at least one resolved person in common)
    AND cosine(draft chunk, event chunk) >= EVENT_MATCH_THRESHOLD   (default 0.94)
    AND compatible dates                (see dates_compatible)

Dates: when both are a year or finer, the years may differ by at most 1 (relatives misremember
a year, as in the 1992/1993 citizenship case, but two summers at the lake 2 years apart are
two memories). A decade ("1970s") is too vague for that, so it keeps the older 2-year
tolerance; an unknown date is compatible with anything. Calibrated on labeled pairs, see
docs/examples/threshold_calibration.md.

The 0.94 default was calibrated on the synthetic data (see docs/architecture.md): our
templated chunks make unrelated events of one family score up to ~0.92.

A second way to link: the **same photo** (perceptual hashes within PHASH_MAX_DISTANCE) with
compatible dates. With dates too far apart it is not linked, because one photo can illustrate
two different memories; the pair is logged as a candidate instead.

When an upload links, its media is attached to that event instead of creating a duplicate.
Then each new verified fact is compared with the event's existing verified facts of the same
field; if they disagree (e.g. 1992 vs 1993), both are put in one conflict group. Conflicts are
shown to the family and never resolved automatically.

Pairs that were not linked but are close (similarity >= DUPLICATE_CANDIDATE_MIN and a shared
person, or the same photo) are logged to duplicate_candidates for the family to decide.
Nothing acts on those decisions yet: a wrong merge mixes two memories' facts, which is worse
than a missed one.
"""

from dataclasses import dataclass

from reminisce_common.dates import date_precision, year_of
from reminisce_common.schemas import Fact
from steps.extract import supported_by

PRECISE_DATE_TOLERANCE_YEARS = 1  # both dates a year, month or day
VAGUE_DATE_TOLERANCE_YEARS = 2  # either date only a decade
PRECISE = ("year", "month", "day")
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
    """Unknown dates are compatible with anything; precise dates within 1 year; else 2."""
    ya, yb = year_of(a), year_of(b)
    if ya is None or yb is None:
        return True
    precise = date_precision(a) in PRECISE and date_precision(b) in PRECISE
    tolerance = PRECISE_DATE_TOLERANCE_YEARS if precise else VAGUE_DATE_TOLERANCE_YEARS
    return abs(ya - yb) <= tolerance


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


@dataclass(frozen=True)
class PhotoMatch:
    """An existing event that already has (nearly) the same photo."""

    event_id: str
    distance: int  # differing pHash bits
    approx_date: str | None


def photo_link(matches: list[PhotoMatch], approx_date: str | None) -> PhotoMatch | None:
    """The closest same-photo event with a compatible date, or None (pure)."""
    for match in sorted(matches, key=lambda m: m.distance):
        if dates_compatible(approx_date, match.approx_date):
            return match
    return None


def borderline(
    candidates: list[EventCandidate],
    photo_matches: list[PhotoMatch],
    linked_event_id: str | None,
    person_ids: set[str],
    approx_date: str | None,
    min_similarity: float,
) -> list[tuple[str, float, dict]]:
    """Events to log as possible duplicates of this upload: (event_id, similarity, signals).

    Excludes the event the upload was linked to. Pure: the caller stores the rows.
    """
    by_photo = {m.event_id: m for m in photo_matches}
    out = []
    for cand in candidates:
        if cand.event_id == linked_event_id:
            continue
        photo = by_photo.get(cand.event_id)
        shared = len(person_ids & cand.person_ids)
        if not ((cand.similarity >= min_similarity and shared) or photo):
            continue
        out.append(
            (
                cand.event_id,
                cand.similarity,
                {
                    "similarity": round(cand.similarity, 4),
                    "shared_people": shared,
                    "dates": [approx_date, cand.approx_date],
                    "dates_compatible": dates_compatible(approx_date, cand.approx_date),
                    "same_photo": photo is not None,
                    "phash_distance": photo.distance if photo else None,
                },
            )
        )
    return out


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
