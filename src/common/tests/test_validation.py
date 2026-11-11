"""Consistency checks on family data (shared by the collector and the generator)."""

from datetime import date

import pytest

from reminisce_common.dates import parse_year
from reminisce_common.validation import (
    DataValidationError,
    find_person,
    validate_all,
    validate_family,
)


def test_parse_year_formats():
    assert parse_year("1985-09-14") == 1985
    assert parse_year("1970s") == 1970
    assert parse_year(None) is None
    with pytest.raises(ValueError):
        parse_year("Sept 1985")


def test_find_person_ignores_honorifics(make_family):
    family = make_family()
    assert find_person(family, "Grandma May").name == "May Lee"
    assert find_person(family, "Uncle Bob") is None


def test_valid_family_has_no_problems(make_family):
    assert validate_family(make_family()) == []


def test_event_before_birth_is_rejected(make_family):
    family = make_family()
    family.uploads[0].notes.approx_date = "1960"
    problems = validate_family(family)
    assert any("before their birth" in p for p in problems)


def test_future_date_and_missing_file_and_empty_notes(make_family, tmp_path):
    family = make_family()
    up = family.uploads[0]
    up.notes.approx_date = "2999"
    up.notes.notes = "  "
    up.photo_path = tmp_path / "missing.jpg"
    problems = validate_family(family, today=date(2026, 1, 1))
    assert any("outside" in p for p in problems)
    assert any("empty" in p for p in problems)
    assert any("not found" in p for p in problems)


def test_unknown_uploader_and_implausible_ages(make_family):
    family = make_family()
    family.uploads[0].notes.uploader_name = "Stranger"
    family.people[1].birth_year = 1955  # a daughter 5 years younger than her mother
    problems = validate_family(family)
    assert any("not in the family" in p for p in problems)
    assert any("too close in age" in p for p in problems)


def test_validate_all_raises_with_every_problem(make_family):
    bad = make_family()
    bad.uploads[0].notes.notes = ""
    with pytest.raises(DataValidationError, match="empty"):
        validate_all([bad, make_family()])  # also a duplicate family id


def test_file_checks_can_be_skipped(make_family, tmp_path):
    family = make_family()
    family.uploads[0].photo_path = tmp_path / "missing.jpg"
    assert validate_family(family, check_files=False) == []
