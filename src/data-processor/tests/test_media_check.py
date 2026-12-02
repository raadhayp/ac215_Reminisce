"""The swap rule on hand-made unit vectors (no model, no database)."""

from steps.media_check import suspected_swaps, swap_gain

BEACH, PARK, KITCHEN = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]


def test_swapped_voice_notes_are_suspected():
    own = (BEACH, PARK)  # the beach photo carries the park voice note
    others = {"park": (PARK, BEACH), "kitchen": (KITCHEN, KITCHEN)}
    assert swap_gain(own, others["park"]) == 2.0
    assert suspected_swaps(own, others, margin=0.02) == ["park"]


def test_genuine_pairs_are_not_suspected():
    own = (BEACH, BEACH)
    others = {"park": (PARK, PARK), "kitchen": (KITCHEN, KITCHEN)}
    assert suspected_swaps(own, others, margin=0.0) == []


def test_gain_must_exceed_the_margin():
    own = (BEACH, [0.8, 0.6, 0.0])  # fits its own photo a little better than the park photo
    other = (PARK, [0.6, 0.8, 0.0])
    assert swap_gain(own, other) < 0
    assert suspected_swaps(own, {"park": other}, margin=-1.0) == ["park"]
    assert suspected_swaps(own, {"park": other}, margin=0.0) == []


def test_single_photo_family_is_never_flagged():
    """No other photo, nothing to swap with: no absolute fallback."""
    assert suspected_swaps((BEACH, PARK), {}, margin=0.02) == []
