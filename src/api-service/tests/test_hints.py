"""The baseline hint ladder uses only verified, undisputed facts."""

from hints import build_hint_ladder, date_text, round_robin_order

FACTS = [
    {"field": "place", "value": "Scarborough Beach", "verified": True, "conflict_group": None},
    {"field": "person", "value": "Joseph Russo", "verified": True, "conflict_group": None},
    {"field": "person", "value": "Rosa Russo", "verified": True, "conflict_group": None},
    {"field": "date", "value": "1967-07", "verified": True, "conflict_group": None},
    {"field": "detail", "value": "they split clam cakes", "verified": True, "conflict_group": None},
    {"field": "detail", "value": "LLM GUESS", "verified": False, "conflict_group": None},
    {"field": "date", "value": "1968", "verified": True, "conflict_group": "g1"},
]


def test_ladder_has_four_levels_from_verified_facts_only():
    ladder = build_hint_ladder(FACTS, focal_name="Rosa Russo")
    assert [h["level"] for h in ladder] == [0, 1, 2, 3]
    text = " ".join(h["text"] for h in ladder)
    assert "LLM GUESS" not in text  # unverified
    assert "1968" not in text  # disputed
    assert "Rosa Russo" not in text  # the focal person is not told who they are
    assert ladder[1]["text"] == "This was at Scarborough Beach."
    assert ladder[2]["text"] == "You were there with Joseph Russo."
    assert ladder[3]["text"] == "It was July 1967. They split clam cakes."


def test_ladder_with_few_facts_still_has_four_levels():
    ladder = build_hint_ladder([{"field": "detail", "value": "it snowed", "verified": True}])
    assert len(ladder) == 4
    assert ladder[3]["text"] == "It snowed."
    assert build_hint_ladder([])[3]["text"] == ladder[0]["text"]


def test_ladder_prefers_details_that_read_naturally():
    facts = [
        {"field": "detail", "value": "Dad drove us home", "verified": True},
        {"field": "detail", "value": "the blanket was yellow", "verified": True},
    ]
    assert build_hint_ladder(facts)[3]["text"] == "The blanket was yellow."


def test_date_text_and_round_robin():
    assert date_text("1970-10-10") == "October 10, 1970"
    assert date_text("1970s") == "the 1970s"
    assert date_text("1999") == "1999"
    order = round_robin_order(["a", "b", "c"], 42, "fam")
    assert order == round_robin_order(["c", "b", "a"], 42, "fam")
    assert sorted(order) == ["a", "b", "c"]
