"""Consistency checks run before anything is written to the database.

Schema checks (types, required fields) already happened in pydantic. These are the
cross-field rules a schema cannot express. Every problem is collected, then the collector
stops with the full list, so one run shows everything that needs fixing.
"""

import re
from datetime import date

from models import CollectedFamily, CollectedPerson

MIN_YEAR = 1900
CHILD_RELATIONSHIPS = {"son", "daughter", "grandson", "granddaughter", "grandchild"}
HONORIFICS = {
    "grandma",
    "grandpa",
    "grandmother",
    "grandfather",
    "nonna",
    "nonno",
    "nne",
    "aunt",
    "auntie",
    "uncle",
    "mom",
    "mum",
    "dad",
    "mr",
    "mrs",
    "ms",
    "dr",
}


class DataValidationError(Exception):
    """Raised with every problem found, one per line."""


def parse_year(approx_date: str | None) -> int | None:
    """Year from 'YYYY', 'YYYY-MM', 'YYYY-MM-DD' or 'YYYYs'; None if absent."""
    if not approx_date:
        return None
    match = re.fullmatch(r"(\d{4})(s|-\d{2}|-\d{2}-\d{2})?", approx_date.strip())
    if not match:
        raise ValueError(
            f"unrecognised date {approx_date!r} (use YYYY, YYYY-MM, YYYY-MM-DD or YYYYs)"
        )
    return int(match.group(1))


def find_person(family: CollectedFamily, mention: str) -> CollectedPerson | None:
    """Exact-ish lookup used only for validation: full name, alias, or first name.

    Honorifics ('Grandma Rosa') are ignored. Anything unmatched is fine here — the
    processor's entity resolution decides who it is (or flags it for confirmation).
    """
    words = [w for w in re.findall(r"[a-z]+", mention.lower()) if w not in HONORIFICS]
    for person in family.people:
        names = [person.name.lower(), *(a.lower() for a in person.aliases)]
        if " ".join(words) in names or (words and words[0] == person.name.lower().split()[0]):
            return person
    return None


def validate_family(family: CollectedFamily, today: date | None = None) -> list[str]:
    """Return a list of human-readable problems (empty if the family is valid)."""
    today = today or date.today()
    problems: list[str] = []
    where = f"[{family.family_id}]"

    focal = [p for p in family.people if p.is_focal]
    if len(focal) != 1:
        problems.append(f"{where} expected exactly one focal person, found {len(focal)}")
    names = [p.name for p in family.people]
    if len(names) != len(set(names)):
        problems.append(f"{where} duplicate person names")

    for person in family.people:
        if person.birth_year is not None and not MIN_YEAR <= person.birth_year <= today.year:
            problems.append(f"{where} {person.name}: implausible birth year {person.birth_year}")
        if (
            focal
            and person.relationship in CHILD_RELATIONSHIPS
            and person.birth_year
            and focal[0].birth_year
            and person.birth_year < focal[0].birth_year + 14
        ):
            problems.append(
                f"{where} {person.name} ({person.relationship}) is too close in age "
                f"to {focal[0].name}"
            )

    for i, upload in enumerate(family.uploads):
        notes = upload.notes
        label = f"{where} upload {i} ({upload.photo_path.name})"
        if not notes.notes.strip():
            problems.append(f"{label}: narrative notes are empty")
        if family.source == "synthetic" and find_person(family, notes.uploader_name) is None:
            problems.append(f"{label}: uploader {notes.uploader_name!r} is not in the family")
        if not upload.photo_path.is_file():
            problems.append(f"{label}: photo file not found: {upload.photo_path}")
        if upload.audio_path is not None and not upload.audio_path.is_file():
            problems.append(f"{label}: voice note not found: {upload.audio_path}")
        try:
            year = parse_year(notes.approx_date)
        except ValueError as exc:
            problems.append(f"{label}: {exc}")
            continue
        if year is None:
            continue
        if not MIN_YEAR <= year <= today.year:
            problems.append(f"{label}: date {notes.approx_date} is outside {MIN_YEAR}-{today.year}")
        for mention in notes.people_mentioned:
            person = find_person(family, mention)
            if person and person.birth_year and year < person.birth_year:
                problems.append(
                    f"{label}: {mention} appears in {year}, before their birth "
                    f"in {person.birth_year}"
                )
    return problems


def validate_all(families: list[CollectedFamily], today: date | None = None) -> None:
    """Validate every family; raise DataValidationError listing all problems."""
    problems = [p for family in families for p in validate_family(family, today)]
    ids = [f.family_id for f in families]
    if len(ids) != len(set(ids)):
        problems.append("duplicate family_id across synthetic and real data")
    if problems:
        raise DataValidationError("\n".join(problems))
