"""The template writer: prose for a family spec without any model call (MOCK_MODELS=true).

Every choice comes from a random stream seeded by (seed, family, memory, upload, attempt),
so the same config gives byte-identical text, a retry gives different text, and two families
never share a stream. Sentences come from the theme banks in phrases.py.
"""

import random
import string

from generator.banks import CULTURES
from generator.phrases import (
    CLOSERS,
    FILLERS,
    SHORT_NOTES,
    THEMES,
    VOICE_CLOSERS,
    VOICE_OPENERS,
)
from generator.sampling import rng_for
from generator.specs import (
    FamilySpec,
    MemorySpec,
    PersonSpec,
    UploadSpec,
    WrittenFamily,
    WrittenMemory,
    WrittenUpload,
)

MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
NUMBERS = ("no", "one", "two", "three", "four", "five", "six")
PRONOUNS = {"female": ("she", "her", "her"), "male": ("he", "him", "his")}


def when_phrase(approx_date: str | None) -> str | None:
    """'1972-07' -> 'in July 1972'; '1970s' -> 'in the 1970s'; None -> None."""
    if not approx_date:
        return None
    if approx_date.endswith("s"):
        return f"in the {approx_date}"
    parts = approx_date.split("-")
    if len(parts) == 1:
        return f"in {parts[0]}"
    month = MONTHS[int(parts[1]) - 1]
    if len(parts) == 2:
        return f"in {month} {parts[0]}"
    return f"on {month} {int(parts[2])}, {parts[0]}"


def focal_reference(focal: PersonSpec, uploader: PersonSpec) -> str:
    """How the uploader would refer to the focal person: 'Mom', 'Grandpa' or a first name."""
    first = focal.name.split()[0]
    female = focal.gender == "female"
    if uploader.relationship in ("son", "daughter"):
        return "Mom" if female else "Dad"
    if uploader.relationship in ("grandson", "granddaughter"):
        return "Grandma" if female else "Grandpa"
    return first


def _pick(rng: random.Random, templates: tuple[str, ...], slots: dict, k: int = 1) -> list[str]:
    """k distinct templates whose slots can all be filled, rendered."""
    usable = [t for t in templates if all(slots.get(name) for name in _slot_names(t))]
    chosen = rng.sample(usable, k=min(k, len(usable)))
    return [t.format(**slots) for t in chosen]


def _slot_names(template: str) -> list[str]:
    """Names of the {slots} in a template."""
    return [name for _, name, _, _ in string.Formatter().parse(template) if name]


def _era(year: int | None) -> str:
    """Photo-style phrase for the year ("a 1970s faded color")."""
    if year is None:
        return "an undated"
    if year < 1960:
        return f"a {year // 10 * 10}s black-and-white"
    if year < 1985:
        return f"a {year // 10 * 10}s faded color"
    if year < 2005:
        return f"a {year // 10 * 10}s color"
    return "a recent digital"


def write_upload(
    rng: random.Random, family: FamilySpec, memory: MemorySpec, upload: UploadSpec
) -> WrittenUpload:
    """Caption, notes, photo prompt and (if planned) a voice-note script for one upload."""
    people = {p.name: p for p in family.people}
    focal = people[family.focal_person]
    uploader = people[upload.uploader]
    first = focal.name.split()[0]
    theme = THEMES[memory.theme]
    subj, obj, pos = PRONOUNS[focal.gender]
    year = int(upload.approx_date[:4]) if upload.approx_date else None
    others = [n for n in upload.people_mentioned if n != first]
    ref = focal_reference(focal, uploader)
    city = (upload.place or family.home).split(", ")[-2]
    when = when_phrase(upload.approx_date)
    slots = {
        "ref": ref,
        "subj": subj,
        "subj_cap": subj.capitalize(),
        "obj": obj,
        "pos": pos,
        "other": others[-1] if others else None,
        "when": when,
        "when_cap": when[0].upper() + when[1:] if when else None,
        "city": city,
        "surname": focal.name.split()[-1],
        "dish": rng.choice(CULTURES[family.culture].dishes),
        "age": str(year - focal.birth_year) if year else None,
    }
    caption = _pick(rng, theme.captions, slots)[0]

    if upload.sparse == "short":
        notes = _pick(rng, SHORT_NOTES, slots)[0]
    else:
        # With nobody else named, open with the focal person's name so the notes name someone.
        openers = theme.openers
        opener_slots = slots
        if not others and not upload.sparse:
            openers = tuple(t for t in theme.openers if "{ref}" in t)
            opener_slots = {**slots, "ref": first}
        sentences = _pick(rng, openers, opener_slots)
        n_details = rng.choice([2, 3])
        # A persona's verbosity changes only how many detail sentences are used.
        verbosity = family.personas.get(upload.uploader, {}).get("verbosity")
        n_details = {"terse": n_details - 1, "expansive": 5}.get(verbosity, n_details)
        sentences += _pick(rng, theme.details, slots, k=n_details)
        # Everyone in people_mentioned is named somewhere in the notes.
        missing = [o for o in others if o not in " ".join(sentences)]
        if missing:
            verb = "was" if len(missing) == 1 else "were"
            sentences.append(f"{' and '.join(missing)} {verb} there too.")
        if rng.random() < 0.6:
            sentences += _pick(rng, CLOSERS, slots)
        notes = " ".join(sentences)

    count = len(upload.people_mentioned) or rng.randint(1, 3)
    scene = rng.choice(theme.scenes)
    photo_prompt = (
        f"{_era(year)[0].upper()}{_era(year)[1:]} photograph of {scene}, "
        f"{NUMBERS[min(count, 6)]} {'person' if count == 1 else 'people'} visible, "
        "natural light, no text"
    )
    script = None
    if upload.voice_speaker:
        script = voice_script(rng, caption, notes)
    return WrittenUpload(
        caption=caption, notes=notes, photo_prompt=photo_prompt, voice_script=script
    )


def voice_script(rng: random.Random, caption: str, notes: str) -> str:
    """A spoken version of the notes with fillers and pauses (the processor measures pauses)."""
    first, _, rest = caption.partition(" ")
    if first in ("The", "A", "An"):  # "this is The wedding" -> "this is the wedding"
        caption = f"{first.lower()} {rest}"
    opener = rng.choice(VOICE_OPENERS).format(caption=caption)
    spoken = []
    for sentence in [s for s in notes.split(". ") if s][:3]:
        tokens = sentence.rstrip(".").split()
        if len(tokens) > 4:
            tokens.insert(rng.randint(1, len(tokens) - 2), rng.choice(FILLERS))
        line = " ".join(tokens)
        spoken.append(line + rng.choice([".", "...", ". Um..."]))
    return " ".join([opener, *spoken, rng.choice(VOICE_CLOSERS)])


def write_family(family: FamilySpec, seed: int, attempt: int) -> WrittenFamily:
    """Prose for every upload in the family."""
    memories = []
    for memory in family.memories:
        uploads = []
        for i, upload in enumerate(memory.uploads):
            rng = rng_for(seed, "write", family.family_id, memory.memory_key, i, attempt)
            uploads.append(write_upload(rng, family, memory, upload))
        memories.append(WrittenMemory(memory_key=memory.memory_key, uploads=uploads))
    return WrittenFamily(memories=memories)
