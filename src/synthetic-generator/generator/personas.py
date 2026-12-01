"""The persona engine: five narrator traits, sampled per uploader, used as style only.

A persona changes how someone writes (length, tone, what they notice, how they give dates,
their register). It never changes what happened: the planner has already fixed every date,
place and person, and the checks reject notes that contradict them. Each trait value maps to
one plain instruction the writer receives next to the uploader's name.
"""

from generator.sampling import rng_for

TRAITS: dict[str, dict[str, str]] = {
    "verbosity": {
        "terse": "Writes briefly: notes of 10-30 words, short sentences or fragments.",
        "moderate": "Writes a normal amount: notes of 30-70 words.",
        "expansive": "Writes at length: notes of 70-130 words, with asides.",
    },
    "warmth": {
        "reserved": "Matter-of-fact and understated; few exclamations or endearments.",
        "warm": "Affectionate and gentle in tone.",
        "effusive": "Openly emotional and enthusiastic; uses endearments and exclamations.",
    },
    "detail_focus": {
        "sensory": "Notices sounds, smells, tastes, weather and light.",
        "people": "Notices what people said and did, and how they got along.",
        "places": "Notices the setting: rooms, streets, buildings, landscape.",
        "objects": "Notices things: clothes, food, cars, gifts, furniture.",
    },
    "date_style": {
        "precise": "Gives the year (and month if known) exactly as planned.",
        "approximate": "Gives dates loosely ('around then', 'in the early seventies'), "
        "never a different year than planned.",
        "relative": "Anchors time to life events ('the summer before the wedding') rather "
        "than to years, never contradicting the planned date.",
    },
    "register": {
        "plain": "Plain everyday English.",
        "formal": "Careful, slightly formal English, full sentences.",
        "colloquial": "Casual and chatty, with contractions and family slang.",
        "heritage_words": "Everyday English with a few words from the family's heritage "
        "language (food, kinship terms, greetings), used naturally.",
    },
}


def sample_persona(seed: int, family_id: str, person: str, weights: dict) -> dict[str, str]:
    """One value per configured trait, from its own seeded stream (stable per person)."""
    rng = rng_for(seed, "persona", family_id, person)
    persona = {}
    for trait in sorted(weights):
        values = sorted(weights[trait])
        persona[trait] = rng.choices(values, weights=[weights[trait][v] for v in values])[0]
    return persona


def describe(persona: dict[str, str]) -> list[str]:
    """The persona as the style instructions the writer receives."""
    return [TRAITS[trait][value] for trait, value in sorted(persona.items())]
