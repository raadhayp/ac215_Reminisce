"""Provenance is assigned by evidence in code, not by the LLM's claim."""

from reminisce_common.schemas import ExtractedEvent, FamilyNotes, SceneDescription, Transcript
from steps.extract import assign_provenance, normalize, supported_by

NOTES = FamilyNotes(
    uploader_name="Daniel Russo",
    notes="Mom met Dad at Scarborough Beach in the summer of 1967. They split clam cakes.",
    approx_date="1967-07",
    place="Scarborough Beach, Narragansett, RI",
    people_mentioned=["Rosa", "Joseph"],
)
SCENE = SceneDescription(
    setting="sandy beach",
    activities=["laughing"],
    objects=["umbrella"],
    num_people=2,
    approx_era="1960s",
    mood="joyful",
)
TRANSCRIPT = Transcript(text="Dad was the lifeguard, um, he chased the umbrella.", words=[], raw={})


def sv(value, claimed):
    return {"value": value, "claimed_source": claimed}


def extracted(**over):
    base = dict(
        title="Meeting at the beach",
        summary="They met.",
        approx_date=sv("1967", "family_notes"),
        place=sv("Scarborough Beach", "family_notes"),
        people=[],
        details=[],
        emotional_weight=5,
    )
    base.update(over)
    return ExtractedEvent.model_validate(base)


def test_normalize_and_support():
    assert normalize("  Clam-Cakes!! ") == "clam cakes"
    assert supported_by("split clam cakes", NOTES.notes)
    assert supported_by("clam cakes split", NOTES.notes)  # word order does not matter
    assert not supported_by("ate lobster", NOTES.notes)


def test_false_family_claim_is_downgraded():
    facts = assign_provenance(
        extracted(details=[sv("They ate lobster rolls", "family_notes")]), NOTES, None, None
    )
    lobster = next(f for f in facts if "lobster" in f.value)
    assert lobster.verified is False and lobster.source == "llm_inferred"


def test_structured_fields_are_verified_and_not_duplicated():
    facts = assign_provenance(extracted(), NOTES, None, None)
    dates = [f for f in facts if f.field == "date"]
    assert len(dates) == 1 and dates[0].verified and dates[0].value == "1967-07"
    assert {f.value for f in facts if f.field == "person"} == {"Rosa", "Joseph"}
    assert all(f.source == "family_upload" for f in facts if f.verified)


def test_transcript_and_scene_sources_stay_unverified():
    facts = assign_provenance(
        extracted(
            details=[
                sv("Dad was the lifeguard", "transcript"),
                sv("umbrella", "scene"),
                sv("Dad was the lifeguard", "transcript"),
            ]
        ),
        NOTES,
        TRANSCRIPT,
        SCENE,
    )
    by_value = {f.value: f for f in facts}
    assert by_value["Dad was the lifeguard"].source == "transcript"
    assert by_value["umbrella"].source == "vlm"
    assert not by_value["umbrella"].verified
    assert sum(f.value == "Dad was the lifeguard" for f in facts) == 1


def test_claimed_transcript_not_in_transcript_is_inferred():
    facts = assign_provenance(
        extracted(details=[sv("He won a medal", "transcript")]), NOTES, TRANSCRIPT, SCENE
    )
    assert next(f for f in facts if f.value == "He won a medal").source == "llm_inferred"


def test_mock_extraction_uses_only_family_fields(settings):
    import models

    event = models.extract_event(NOTES, None, None, "real")
    facts = assign_provenance(event, NOTES, None, None)
    assert all(f.verified for f in facts)
    assert event.summary == NOTES.notes
