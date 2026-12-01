"""Consistency checks on family data, shared by the collector and the synthetic-generator.

Schema checks (types, required fields) already happened in pydantic. These are the
cross-field rules a schema cannot express. Every problem is collected, so one run shows
everything that needs fixing: the collector stops with the full list, and the generator
feeds it back into a retry.
"""

from datetime import date

from reminisce_common import names
from reminisce_common.dates import parse_year
from reminisce_common.family_data import CollectedFamily, CollectedPerson

MIN_YEAR = 1900
CHILD_RELATIONSHIPS = {"son", "daughter", "grandson", "granddaughter", "grandchild"}


class DataValidationError(Exception):
    """Raised with every problem found, one per line."""


def resolve_person(family: CollectedFamily, mention: str) -> tuple[CollectedPerson | None, str]:
    """(family member, rule) for a name mention, decided by names.resolve.

    The same resolver as the processor and the collector's registration, so a name that
    passes validation is found again later. Honorifics ('Grandma Rosa') are ignored; the rule
    is 'ambiguous' when several people match and nothing breaks the tie.
    """
    people = [
        names.Candidate(str(i), p.name, tuple(p.aliases), p.relationship)
        for i, p in enumerate(family.people)
    ]
    result = names.resolve(mention, people)
    return (family.people[int(result.person_id)] if result.person_id else None), result.rule


def find_person(family: CollectedFamily, mention: str) -> CollectedPerson | None:
    """The one family member a mention refers to, or None (unmatched or ambiguous)."""
    return resolve_person(family, mention)[0]


def validate_family(
    family: CollectedFamily, today: date | None = None, check_files: bool = True
) -> list[str]:
    """Return a list of human-readable problems (empty if the family is valid).

    `check_files=False` skips the media-file checks: the generator validates a family's text
    before paying for its photos and voice notes.
    """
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
        uploader, rule = resolve_person(family, notes.uploader_name)
        if rule == "ambiguous":
            problems.append(
                f"{label}: uploader {notes.uploader_name!r} matches more than one person; "
                "use their full name"
            )
        elif family.source != "real" and uploader is None:
            problems.append(f"{label}: uploader {notes.uploader_name!r} is not in the family")
        if check_files and not upload.photo_path.is_file():
            problems.append(f"{label}: photo file not found: {upload.photo_path}")
        if check_files and upload.audio_path is not None and not upload.audio_path.is_file():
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
        problems.append("duplicate family_id across synthetic, generated and real data")
    if problems:
        raise DataValidationError("\n".join(problems))
