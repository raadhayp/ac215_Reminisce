"""Chunk text is deterministic and keeps unverified scene text labelled."""

import random

from reminisce_common.dates import date_precision
from steps.chunk import ChunkFact, ChunkInput, build_chunk_text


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


def test_date_precision():
    assert [date_precision(d) for d in ["1970-10-10", "1970-10", "1970", "1970s", None, "x"]] == [
        "day",
        "month",
        "year",
        "decade",
        "unknown",
        "unknown",
    ]
