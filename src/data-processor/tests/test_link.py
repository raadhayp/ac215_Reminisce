"""Event linking rules and conflict detection."""

from reminisce_common.schemas import Fact
from steps.link import (
    EventCandidate,
    ExistingFact,
    choose_event,
    dates_compatible,
    disagrees,
    find_conflicts,
)


def cand(sim, date="1992", people=("grace",)):
    return EventCandidate("e1", sim, date, frozenset(people))


def test_dates_compatible():
    assert dates_compatible("1992", "1993")  # relatives disagree by a year: same event
    assert dates_compatible("1992-05", "1993-01-14")
    assert not dates_compatible("1992", "1994")  # precise dates 2 years apart: different events
    assert not dates_compatible("2007-12", "2009")
    assert dates_compatible("1970s", "1972")  # a decade keeps the 2-year tolerance
    assert not dates_compatible("1970s", "1973")
    assert not dates_compatible("1992", "1999-06")
    assert dates_compatible(None, "1992")


def test_choose_event_requires_every_rule():
    assert choose_event([cand(0.9)], {"grace"}, "1993", 0.85).event_id == "e1"
    assert choose_event([cand(0.80)], {"grace"}, "1993", 0.85) is None  # not similar
    assert choose_event([cand(0.9)], {"chidi"}, "1993", 0.85) is None  # no shared people
    assert choose_event([cand(0.9, "1970")], {"grace"}, "1993", 0.85) is None  # dates too far
    assert choose_event([], {"grace"}, None, 0.85) is None


def test_conflicting_year_is_detected():
    new = [
        Fact(field="date", value="1993", source="family_upload", verified=True),
        Fact(
            field="place",
            value="Federal courthouse, Houston, TX",
            source="family_upload",
            verified=True,
        ),
        Fact(field="detail", value="Different detail", source="family_upload", verified=True),
        Fact(field="date", value="1990", source="llm_inferred", verified=False),
    ]
    existing = [
        ExistingFact("f1", "date", "1992", None),
        ExistingFact("f2", "place", "Federal courthouse, Houston, TX", None),
    ]
    conflicts = find_conflicts(new, existing)
    assert [(i, old.id) for i, old in conflicts] == [(0, "f1")]


def test_disagrees():
    assert disagrees("date", "1992-05", "1993")
    assert not disagrees("date", "1992-05", "1992")
    assert not disagrees("place", "Houston", "Federal courthouse, Houston, TX")
    assert disagrees("place", "Dallas", "Houston")
    assert not disagrees("detail", "a", "b")


def test_photo_link_needs_compatible_dates():
    from steps.link import PhotoMatch, photo_link

    near, far = PhotoMatch("e1", 3, "1972-07"), PhotoMatch("e2", 0, "2018")
    assert photo_link([far, near], "1973").event_id == "e1"  # closest *compatible* match
    assert photo_link([far], "1973") is None  # same photo, years apart: not a link


def test_borderline_logs_close_pairs_and_same_photos_but_not_the_linked_event():
    from steps.link import PhotoMatch, borderline

    cands = [
        cand(0.95),
        EventCandidate("e2", 0.91, "1990", frozenset({"grace"})),
        EventCandidate("e3", 0.80, "1990", frozenset({"grace"})),
        EventCandidate("e4", 0.93, "1990", frozenset({"chidi"})),
        EventCandidate("e5", 0.70, "2018", frozenset()),
    ]
    rows = borderline(cands, [PhotoMatch("e5", 0, "2018")], "e1", {"grace"}, "1992", 0.90)
    assert [r[0] for r in rows] == ["e2", "e5"]  # e3 too far, e4 shares nobody, e1 linked
    assert rows[1][2]["same_photo"] and not rows[1][2]["dates_compatible"]
