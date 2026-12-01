"""Does a voice note describe its photo? A post-check for swapped or mismatched media.

A family member can attach a voice note (and notes) to the wrong photo; in the pilot two
photos were swapped and nothing noticed. We embed the photo's scene description and what
the family said about it (transcript plus written notes) with the same embedding model as
retrieval, and compare them. A low cosine similarity does not decide anything: it only puts
the photo in the family's review list (media_flags), like a duplicate candidate.
"""

from reminisce_common.embeddings import embed


def match_score(scene_line: str, transcript_text: str, notes_text: str) -> float:
    """Cosine similarity of the scene text and the family's words about the photo (pure).

    embed() returns unit vectors, so the dot product is the cosine.
    """
    spoken = " ".join(t for t in (transcript_text, notes_text) if t and t.strip())
    scene_vec, spoken_vec = embed([scene_line, spoken])
    return sum(a * b for a, b in zip(scene_vec, spoken_vec, strict=True))
