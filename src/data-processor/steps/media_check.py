"""Does a voice note describe its photo? A post-check for swapped media within a family.

A family member can attach a voice note (and notes) to the wrong photo; in the pilot two
photos were swapped and nothing noticed. We embed each photo's scene description and what
the family said about it (transcript plus written notes) with the same embedding model as
retrieval. The test is relative, within one family: two photos are a suspected swap when
their voice notes fit each other's photos better than their own, by MEDIA_MISMATCH_MARGIN.
Comparing pairings of the same two photos and voices cancels out photos (and voices) that
score high or low against everything, which an absolute cosine threshold cannot. A flag
decides nothing: it only puts the photo in the family's review list (media_flags).
"""

from reminisce_common.embeddings import embed

# (scene vector, spoken vector) for one photo.
Pair = tuple[list[float], list[float]]


def spoken_text(transcript_text: str, notes_text: str) -> str:
    """What the family said about a photo: the voice-note transcript and the written notes."""
    return " ".join(t for t in (transcript_text, notes_text) if t and t.strip())


def cosine(a: list[float], b: list[float]) -> float:
    """embed() returns unit vectors, so the dot product is the cosine."""
    return sum(x * y for x, y in zip(a, b, strict=True))


def pair_vectors(scene_line: str, spoken: str) -> Pair:
    """Embed a photo's scene text and the family's words about it."""
    scene_vec, spoken_vec = embed([scene_line, spoken])
    return scene_vec, spoken_vec


def swap_gain(a: Pair, b: Pair) -> float:
    """How much better photos a and b match if their voice notes are swapped (pure).

    Positive: each voice note fits the other photo better than its own, taken together.
    """
    return cosine(a[0], b[1]) + cosine(b[0], a[1]) - cosine(a[0], a[1]) - cosine(b[0], b[1])


def suspected_swaps(own: Pair, others: dict[str, Pair], margin: float) -> list[str]:
    """Ids of the family's other photos that look swapped with this one (pure).

    `others` must hold only photos of the same family. With no other photo there is nothing
    to swap with, so nothing is flagged (no absolute fallback: see docs/architecture.md).
    """
    return [pid for pid, other in others.items() if swap_gain(own, other) > margin]
