"""Chunk text is deterministic and keeps unverified scene text labelled."""

import random

from reminisce_common.chunks import ChunkFact, ChunkInput, build_chunk_text, scene_text
from reminisce_common.schemas import SceneDescription


def sample(facts):
    return ChunkInput(
        title="Wedding",
        summary="They married.",
        place="Providence",
        life_period="young_adult",
        people=["Rosa Russo", "Joseph Russo"],
        facts=facts,
        scenes=["setting: church steps; mood: joyful"],
    )


def test_chunk_text_is_deterministic_regardless_of_order():
    facts = [
        ChunkFact("date", "1970-10-10", True),
        ChunkFact("place", "Holy Ghost Church", True),
        ChunkFact("detail", "It rained", True),
        ChunkFact("detail", "Guess", False),
        ChunkFact("date", "1971", True, in_conflict=True),
    ]
    first = build_chunk_text(sample(facts))
    shuffled = facts[:]
    random.Random(1).shuffle(shuffled)
    assert build_chunk_text(sample(shuffled)) == first
    assert "Guess" not in first  # unverified facts are not listed as verified
    assert "(family members disagree)" in first
    assert first.splitlines()[0] == "Title: Wedding"
    assert "Scene (unverified): setting: church steps" in first


def test_chunk_without_verified_facts_or_place():
    text = build_chunk_text(
        ChunkInput("Picnic", "A picnic.", None, "unknown", [], [ChunkFact("detail", "x", False)])
    )
    assert "- none yet" in text and "Place: unknown" in text and "People: unknown" in text


def test_model_guessed_place_and_people_are_marked_unverified():
    """The Place/People lines come from the event, which a model guess can fill."""
    guessed = build_chunk_text(sample([ChunkFact("person", "Rosa Russo", True)]))
    assert "Place: Providence (unverified)" in guessed
    assert "People: Joseph Russo (unverified), Rosa Russo" in guessed
    given = build_chunk_text(
        sample(
            [
                ChunkFact("place", "Providence", True),
                ChunkFact("person", "Joseph Russo", True),
                ChunkFact("person", "Rosa Russo", True),
            ]
        )
    )
    assert "Place: Providence\n" in given and "People: Joseph Russo, Rosa Russo\n" in given
    assert "(unverified)" not in given.replace("Summary (model-written, unverified)", "").replace(
        "Scene (unverified)", ""
    )


def test_scene_text_has_a_fixed_field_order_and_skips_empty_lists():
    scene = SceneDescription(
        setting="beach",
        activities=[],
        objects=["kite", "umbrella"],
        num_people=3,
        approx_era="1980s",
        mood="relaxed",
    )
    assert scene_text(scene) == (
        "setting: beach; objects: kite, umbrella; people visible: 3; era: 1980s; mood: relaxed"
    )
