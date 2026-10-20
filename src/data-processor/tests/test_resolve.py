"""Entity resolution: aliases, nicknames, honorifics, and unknown people."""

from steps.resolve import Candidate, display_name, is_kinship_only, resolve

FAMILY = [
    Candidate("p1", "Rosa Russo", (), "self"),
    Candidate("p2", "Joseph Russo", (), "husband"),
    Candidate("p3", "Lily Keane", (), "granddaughter"),
    Candidate("p4", "Ada Bell", ("Adaeze",), "daughter"),
]


def test_grandpa_joe_is_joseph():
    result = resolve("Grandpa Joe", FAMILY)
    assert result.person_id == "p2"
    assert result.rule == "nickname:joe->joseph"


def test_honorific_first_name_and_alias():
    assert resolve("Grandma Rosa", FAMILY).person_id == "p1"
    assert resolve("joseph russo", FAMILY).rule == "exact"
    assert resolve("Adaeze", FAMILY).person_id == "p4"


def test_unknown_person_and_kinship_words():
    assert resolve("Nonno Vito", FAMILY).person_id is None
    assert resolve("Mom", FAMILY).rule == "kinship_only"
    assert is_kinship_only("my brother") and not is_kinship_only("Uncle Sal")
    assert display_name("nonno  vito") == "Nonno Vito"


def test_resolution_is_per_family():
    other_family = [Candidate("x1", "Joseph Marsh")]
    assert resolve("Grandpa Joe", other_family).person_id == "x1"
    assert resolve("Grandpa Joe", []).person_id is None


def test_shared_first_name_needs_a_tiebreak():
    family = [Candidate("a", "Liz Smith", (), "aunt"), Candidate("b", "Liz Jones", (), "cousin")]
    assert resolve("Liz", family).rule == "ambiguous"
    assert resolve("Aunt Liz", family).person_id == "a"
