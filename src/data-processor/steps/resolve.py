"""Step 4: entity resolution — which family member does a name mention refer to?

Rule-based and deterministic so every decision can be explained. Only people from the same
family are candidates. For a mention like "Grandpa Joe" we try, in order:

1. exact match on a canonical name or a known alias            ("joseph russo")
2. after dropping honorifics ("Grandpa", "Aunt", "Nonna", ...):
   a. the full name                                             ("joe")
   b. the first name, if exactly one person has it
   c. the first name through a nickname map (Joe -> Joseph), if exactly one person has it
   d. if several people share the first name, a kinship word in the mention
      ("Aunt Liz") that matches someone's relationship breaks the tie
3. no match -> the caller creates a new person with needs_confirmation = true

Bare kinship words with no name ("Mom", "Dad") are not resolved: without knowing who is
speaking and their genders they are ambiguous, so we skip them rather than guess.
"""

import re
from dataclasses import dataclass

HONORIFICS = {
    "grandma",
    "grandpa",
    "grandmother",
    "grandfather",
    "granny",
    "gran",
    "nana",
    "papa",
    "nonna",
    "nonno",
    "nne",
    "abuela",
    "abuelo",
    "aunt",
    "auntie",
    "uncle",
    "cousin",
    "mom",
    "mum",
    "mother",
    "dad",
    "father",
    "mr",
    "mrs",
    "ms",
    "miss",
    "dr",
    "great",
}
KINSHIP_ONLY = HONORIFICS | {
    "me",
    "i",
    "my",
    "brother",
    "sister",
    "son",
    "daughter",
    "husband",
    "wife",
    "baby",
    "family",
    "everyone",
}

NICKNAMES = {
    "joe": "joseph",
    "joey": "joseph",
    "bill": "william",
    "billy": "william",
    "will": "william",
    "liz": "elizabeth",
    "lizzie": "elizabeth",
    "beth": "elizabeth",
    "betty": "elizabeth",
    "bob": "robert",
    "bobby": "robert",
    "rob": "robert",
    "ben": "benjamin",
    "benny": "benjamin",
    "dan": "daniel",
    "danny": "daniel",
    "mike": "michael",
    "jim": "james",
    "jimmy": "james",
    "tom": "thomas",
    "tommy": "thomas",
    "dave": "david",
    "kate": "katherine",
    "katie": "katherine",
    "kathy": "katherine",
    "maggie": "margaret",
    "meg": "margaret",
    "peggy": "margaret",
    "sue": "susan",
    "tony": "anthony",
    "sam": "samuel",
    "chris": "christopher",
    "rosie": "rosa",
    "sal": "salvatore",
    "vinnie": "vincent",
    "ada": "adaeze",
}


@dataclass(frozen=True)
class Candidate:
    """A family member as seen by the resolver."""

    id: str
    canonical_name: str
    aliases: tuple[str, ...] = ()
    relationship: str | None = None


@dataclass(frozen=True)
class Resolution:
    """The outcome for one mention: a person id (or None) and the rule that decided it."""

    mention: str
    person_id: str | None
    rule: str


def normalize(name: str) -> str:
    """Lowercase, letters/apostrophes/spaces only."""
    return " ".join(re.sub(r"[^a-z' ]+", " ", name.lower()).split())


def strip_honorifics(name: str) -> list[str]:
    """Name tokens without honorifics: 'Grandpa Joe' -> ['joe']."""
    return [t for t in normalize(name).split() if t not in HONORIFICS]


def is_kinship_only(mention: str) -> bool:
    """True for mentions like 'Mom' or 'my brother' that contain no actual name."""
    tokens = normalize(mention).split()
    return bool(tokens) and all(t in KINSHIP_ONLY for t in tokens)


def _first(name: str) -> str:
    tokens = strip_honorifics(name)
    return tokens[0] if tokens else ""


def _unique(matches: list[Candidate]) -> Candidate | None:
    return matches[0] if len(matches) == 1 else None


def resolve(mention: str, people: list[Candidate]) -> Resolution:
    """Match one mention against one family's people (pure function)."""
    target = normalize(mention)
    for person in people:
        if target == normalize(person.canonical_name) or target in {
            normalize(a) for a in person.aliases
        }:
            return Resolution(mention, person.id, "exact")

    tokens = strip_honorifics(mention)
    if not tokens:
        return Resolution(mention, None, "kinship_only")
    bare = " ".join(tokens)
    for person in people:
        names = [person.canonical_name, *person.aliases]
        if bare in {" ".join(strip_honorifics(n)) for n in names}:
            return Resolution(mention, person.id, "name_without_honorific")

    first = tokens[0]
    by_first = [p for p in people if first in {_first(n) for n in [p.canonical_name, *p.aliases]}]
    if match := _unique(by_first):
        return Resolution(mention, match.id, "first_name")

    formal = NICKNAMES.get(first)
    by_nick = [p for p in people if formal and formal == _first(p.canonical_name)] if formal else []
    if match := _unique(by_nick):
        return Resolution(mention, match.id, f"nickname:{first}->{formal}")

    pool = by_first or by_nick
    kin = {t for t in normalize(mention).split() if t in HONORIFICS}
    if pool and kin:
        tie = [p for p in pool if p.relationship and kin & set(normalize(p.relationship).split())]
        if match := _unique(tie):
            return Resolution(mention, match.id, "relationship_tiebreak")
    return Resolution(mention, None, "ambiguous" if pool else "no_match")


def display_name(mention: str) -> str:
    """Name for a newly created, unconfirmed person: the mention as written, tidied."""
    return " ".join(w[:1].upper() + w[1:] for w in mention.strip().split())
