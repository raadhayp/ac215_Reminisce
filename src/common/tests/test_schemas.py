"""Shared schemas reject bad input and keep model outputs to their allowed fields."""

import pytest
from pydantic import ValidationError

from reminisce_common.schemas import (
    ExtractedEvent,
    FamilyNotes,
    RetrieveRequest,
    SceneDescription,
)


def test_family_notes_bounds_and_defaults():
    notes = FamilyNotes(uploader_name="Ann", notes="At the lake.")
    assert notes.people_mentioned == [] and notes.emotional_weight is None
    with pytest.raises(ValidationError):
        FamilyNotes(uploader_name="Ann", notes="x", emotional_weight=9)
    with pytest.raises(ValidationError):
        FamilyNotes(notes="missing uploader")


def test_retrieve_request_limits():
    assert RetrieveRequest(family_id="f", query="beach").k == 5
    with pytest.raises(ValidationError):
        RetrieveRequest(family_id="f", query="", k=5)
    with pytest.raises(ValidationError):
        RetrieveRequest(family_id="f", query="q", k=50)


def test_scene_description_has_no_identity_or_date_fields():
    fields = set(SceneDescription.model_fields)
    assert fields == {"setting", "activities", "objects", "num_people", "approx_era", "mood"}
    assert not fields & {"names", "people", "relationships", "date", "year"}


def test_extracted_values_must_carry_a_known_source():
    base = {
        "title": "t",
        "summary": "s",
        "approx_date": None,
        "place": None,
        "people": [],
        "details": [],
        "emotional_weight": None,
    }
    ok = ExtractedEvent.model_validate(
        {**base, "details": [{"value": "x", "claimed_source": "transcript"}]}
    )
    assert ok.details[0].claimed_source == "transcript"
    with pytest.raises(ValidationError):
        ExtractedEvent.model_validate(
            {**base, "details": [{"value": "x", "claimed_source": "a hunch"}]}
        )
