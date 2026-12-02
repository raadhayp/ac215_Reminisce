"""Step 1, plan: turn a config and a seed into one spec per family. No model calls.

The planner decides every structured fact: who is in the family and when they were born,
which memories exist, their dates, places, who uploads them and who is mentioned, which get
voice notes, and which are hard cases. A writer later adds only prose. That keeps the
dataset's diversity and hard cases under the config's control, whatever the writer does.

Outputs: Plan (specs.json), TruthPlan (truth_specs.json, ground-truth side), Labels.
"""

import random
from collections import Counter
from datetime import date

from generator.banks import CULTURES, VOICES, Culture, split_name
from generator.config import GeneratorConfig, targets
from generator.personas import sample_persona
from generator.phrases import THEMES
from generator.sampling import allocate, rng_for
from generator.specs import (
    AliasLabel,
    FamilySpec,
    Labels,
    MemorySpec,
    NearMissLabel,
    PersonSpec,
    Plan,
    SameEventLabel,
    SparseLabel,
    TruthPlan,
    TruthSpec,
    UploadSpec,
)
from reminisce_common.dates import life_period, year_of

YOUNG_FOCAL_AGE = 45  # below this, the focal person's relatives are parents and siblings
HEAVY_THEMES = {"loss", "wedding", "new_baby", "migration"}


def reference_day(config: GeneratorConfig) -> date:
    """The 'today' used for ages and the 'recent' life period, fixed per config.

    Fixing it keeps the output identical when the generator is re-run next year.
    """
    return date(config.reference_year, 7, 1)


def build_plan(config: GeneratorConfig, config_hash: str) -> tuple[Plan, TruthPlan, Labels]:
    """Sample every family spec, the hidden truth specs and the hard-case labels."""
    rng = rng_for(config.seed, "allocate")
    n = config.families
    cultures = allocate(targets(config.cultures), n, rng)
    decades = allocate(targets(config.birth_decades), n, rng)
    structures = allocate(targets(config.structures), n, rng)
    abroad = allocate(
        {"abroad": config.non_us_home_rate, "us": 1 - config.non_us_home_rate}, n, rng
    )

    theme_use: Counter = Counter()
    families = [
        build_family(
            config, i, cultures[i], decades[i], structures[i], abroad[i] == "abroad", theme_use
        )
        for i in range(n)
    ]
    labels = Labels(dataset=config.dataset)
    add_hard_cases(config, families, labels)
    assign_style(config, families)
    truth = TruthPlan(dataset=config.dataset, families=assign_truth(config, families))
    plan = Plan(
        dataset=config.dataset, seed=config.seed, config_hash=config_hash, families=families
    )
    return plan, truth, labels


def assign_style(config: GeneratorConfig, families: list[FamilySpec]) -> None:
    """Writer provider per family (stratified draw from writer_mix) and a persona per uploader.

    Both use their own seeded streams after every fact is fixed, so adding them never
    changes a date, place, person or hard case.
    """
    if config.writer_mix:
        writers = allocate(
            targets(config.writer_mix), len(families), rng_for(config.seed, "writer")
        )
        for family, writer in zip(families, writers, strict=True):
            family.writer = writer
    if config.personas:
        for family in families:
            uploaders = sorted({u.uploader for m in family.memories for u in m.uploads})
            family.personas = {
                name: sample_persona(config.seed, family.family_id, name, config.personas)
                for name in uploaders
            }


# People


def _new_person(
    rng: random.Random,
    culture: Culture,
    gender: str,
    surname: str,
    relationship: str,
    birth_year: int,
    taken: set[str],
) -> PersonSpec:
    """A person with a given name not yet used in this family."""
    bank = culture.female if gender == "female" else culture.male
    choices = [e for e in bank if split_name(e)[0] not in taken] or list(bank)
    given, nickname = split_name(rng.choice(choices))
    taken.add(given)
    return PersonSpec(
        name=f"{given} {surname}",
        relationship=relationship,
        birth_year=birth_year,
        gender=gender,
        nickname=nickname,
    )


def _gendered(gender: str, female: str, male: str) -> str:
    return female if gender == "female" else male


def build_people(
    rng: random.Random, culture: Culture, structure: str, focal: PersonSpec, ref_year: int
) -> list[PersonSpec]:
    """The focal person's relatives (or friends), shaped by the family structure and age."""
    surname = focal.name.split()[-1]
    taken = {focal.name.split()[0]}
    born = focal.birth_year
    young = ref_year - born < YOUNG_FOCAL_AGE
    people: list[PersonSpec] = []

    def add(
        relationship_f: str,
        relationship_m: str,
        year: int,
        family_name: str = surname,
        gender: str | None = None,
    ) -> PersonSpec:
        """Add one relative; gender is random unless the relationship fixes it."""
        gender = gender or rng.choice(["female", "male"])
        person = _new_person(
            rng,
            culture,
            gender,
            family_name,
            _gendered(gender, relationship_f, relationship_m),
            min(year, ref_year - 1),
            taken,
        )
        people.append(person)
        return person

    def other_surname() -> str:
        return rng.choice([s for s in culture.surnames if s != surname])

    if structure == "friends_only":
        for _ in range(rng.randint(2, 3)):
            add("friend", "friend", born + rng.randint(-3, 3), other_surname())
        return people
    if young:
        if structure == "single_uploader":
            add("sister", "brother", born + rng.choice([-5, -3, -2, 2, 3]))
            return people
        mother = add("mother", "mother", born - rng.randint(24, 34), gender="female")
        if structure in ("nuclear", "multigenerational"):
            add("father", "father", born - rng.randint(25, 37), gender="male")
        add("sister", "brother", born + rng.choice([-4, -2, 2, 3, 5]))
        if structure == "multigenerational":
            add(
                "grandmother",
                "grandmother",
                mother.birth_year - rng.randint(22, 30),
                gender="female",
            )
        return people
    # Older focal person: a spouse, children, grandchildren.
    if structure == "single_uploader":
        add("daughter", "son", born + rng.randint(24, 34))
        return people
    add("wife", "husband", born + rng.randint(-4, 4))
    n_children = {"small": 1, "nuclear": rng.randint(2, 3), "multigenerational": 2}[structure]
    children = []
    for k in range(n_children):
        year = born + rng.randint(23, 33) + 2 * k
        married = rng.random() < 0.3
        children.append(add("daughter", "son", year, other_surname() if married else surname))
    if structure == "multigenerational":
        for child in children:
            year = child.birth_year + rng.randint(24, 32)
            if year <= ref_year - 6:
                add("granddaughter", "grandson", year, child.name.split()[-1])
    return people


# Memories


def feasible_periods(birth_year: int, ref: date) -> list[str]:
    """Life periods that can contain at least one past year for this focal person."""
    return [
        p
        for p in ("childhood", "young_adult", "midlife", "recent")
        if _year_range(p, birth_year, ref) is not None
    ]


def _year_range(period: str, birth_year: int, ref: date) -> tuple[int, int] | None:
    """Inclusive event-year range for a life period (matches reminisce_common.dates)."""
    last = ref.year - 1
    if period == "childhood":
        low, high = birth_year + 5, birth_year + 17
    elif period == "young_adult":
        low, high = birth_year + 18, birth_year + 34
    elif period == "midlife":
        low, high = birth_year + 35, ref.year - 11
    else:  # recent
        low, high = max(birth_year + 35, ref.year - 10), last
    high = min(high, last)
    low = max(low, 1900)
    return (low, high) if low <= high else None


def make_date(rng: random.Random, period: str, birth_year: int, ref: date) -> str:
    """A date string inside the period, in one of the four accepted shapes."""
    low, high = _year_range(period, birth_year, ref)
    year = rng.randint(low, high)
    shape = rng.choices(["year", "month", "day", "decade"], weights=[25, 40, 20, 15])[0]
    if shape == "decade":
        decade = f"{year // 10 * 10}s"
        # The decade must not start before the focal person's birth ("1940s" reads as 1940).
        if life_period(decade, birth_year, ref) == period and year // 10 * 10 >= max(
            1900, birth_year
        ):
            return decade
        shape = "year"
    if shape == "year":
        return str(year)
    month = rng.randint(1, 12)
    if shape == "month":
        return f"{year}-{month:02d}"
    return f"{year}-{month:02d}-{rng.randint(1, 28):02d}"


def pick_theme(
    rng: random.Random,
    period: str,
    can_migrate: bool,
    allowed: list[str],
    used: Counter,
    family_used: set[str],
) -> str:
    """The least-used theme (across the whole dataset) that fits the period and family.

    Spreads themes evenly without a global quota; ties are broken by the seeded stream.
    Avoids repeating a theme within one family when possible. Migration fits only families
    who moved to the US (a migration culture with a US home).
    """
    fits = [t for t in allowed if period in THEMES[t].periods and (t != "migration" or can_migrate)]
    fresh = [t for t in fits if t not in family_used] or fits
    low = min(used[t] for t in fresh)
    choice = rng.choice(sorted(t for t in fresh if used[t] == low))
    used[choice] += 1
    family_used.add(choice)
    return choice


def make_place(rng: random.Random, theme: str, surname: str, home: str) -> str:
    """'Venue, City, Region' from the theme's venue templates."""
    city = home.split(",")[0]
    venue = rng.choice(THEMES[theme].venues).format(city=city, surname=surname)
    return f"{venue}, {home}"


def first_name(person: PersonSpec) -> str:
    return person.name.split()[0]


def build_family(
    config: GeneratorConfig,
    index: int,
    culture_key: str,
    decade: str,
    structure: str,
    abroad: bool,
    theme_use: Counter,
) -> FamilySpec:
    """One family: people, memories, uploads, mentions and voice notes."""
    rng = rng_for(config.seed, "family", index)
    ref = reference_day(config)
    culture = CULTURES[culture_key]
    home = rng.choice(culture.abroad_homes if abroad else culture.us_homes)
    birth = min(int(decade[:4]) + rng.randint(0, 9), ref.year - 20)
    gender = rng.choice(["female", "male"])
    surname = rng.choice(culture.surnames)
    focal = _new_person(rng, culture, gender, surname, "self", birth, set())
    focal.is_focal = True
    relatives = build_people(rng, culture, structure, focal, ref.year)
    voices = list(VOICES)
    rng.shuffle(voices)
    for person, voice in zip(relatives, voices, strict=False):
        person.voice = voice
    people = [focal, *relatives]

    # Uploaders: relatives old enough to write (at least 14 at the reference date).
    uploaders = [p for p in relatives if p.birth_year <= ref.year - 14] or relatives
    periods = feasible_periods(birth, ref)
    shares = {p: config.life_periods.get(p, 0) for p in periods}
    count = rng.randint(*config.memories_per_family)
    planned = allocate(targets(shares) if sum(shares.values()) else {periods[0]: 1}, count, rng)

    family_id = f"gen-{config.dataset}-{index + 1:03d}"
    family_themes: set[str] = set()
    memories = []
    for k, period in enumerate(
        sorted(planned, key=["childhood", "young_adult", "midlife", "recent"].index)
    ):
        can_migrate = culture.migration and not abroad
        theme = pick_theme(rng, period, can_migrate, config.themes, theme_use, family_themes)
        approx_date = make_date(rng, period, birth, ref)
        year = year_of(approx_date)
        # A family that moved to the US has childhood memories from abroad.
        grew_up_abroad = can_migrate and period == "childhood" and theme != "migration"
        place_home = rng.choice(culture.abroad_homes) if grew_up_abroad else home
        uploader = rng.choice(uploaders)
        # Who can be in the memory: born by then, not the uploader, and in childhood
        # memories not a spouse (people the focal person met as an adult).
        alive = [
            p
            for p in relatives
            if p.birth_year <= year
            and p.name != uploader.name
            and not (period == "childhood" and p.relationship in ("wife", "husband"))
        ]
        others = rng.sample(alive, k=min(len(alive), rng.choice([1, 1, 2])))
        upload = UploadSpec(
            uploader=uploader.name,
            approx_date=approx_date,
            place=make_place(rng, theme, surname, place_home),
            people_mentioned=[first_name(focal), *(first_name(p) for p in others)],
            emotional_weight=rng.randint(4, 5) if theme in HEAVY_THEMES else rng.randint(2, 5),
            voice_speaker=uploader.name if rng.random() < config.voice_note_rate else None,
        )
        memories.append(
            MemorySpec(
                memory_key=f"m{k + 1:02d}", life_period=period, theme=theme, uploads=[upload]
            )
        )

    name = (
        f"{first_name(focal)}'s friends" if structure == "friends_only" else f"The {surname} family"
    )
    return FamilySpec(
        family_id=family_id,
        family_name=name,
        culture=culture_key,
        home=home,
        home_is_us=not abroad,
        birth_decade=decade,
        structure=structure,
        focal_person=focal.name,
        people=people,
        memories=memories,
    )


# Hard cases


def _target(rate: float, n: int) -> int:
    return round(rate * n)


def add_hard_cases(config: GeneratorConfig, families: list[FamilySpec], labels: Labels) -> None:
    """Add same-event pairs, aliases, near-miss pairs and sparse items, and label each."""
    rng = rng_for(config.seed, "hard_cases")
    rates = config.hard_cases
    ref = reference_day(config)
    n = len(families)

    # Same-event pairs: a second relative uploads the same memory.
    eligible = [f for f in families if len(_uploaders(f, ref)) >= 2]
    chosen = rng.sample(eligible, k=min(len(eligible), _target(rates.same_event_rate, n)))
    n_conflicts = _target(rates.conflict_rate, len(chosen))
    for i, family in enumerate(chosen):
        memory = rng.choice(family.memories)
        first = memory.uploads[0]
        second = first.model_copy(deep=True)
        second.uploader = rng.choice(
            [p.name for p in _uploaders(family, ref) if p.name != first.uploader]
        )
        second.voice_speaker = None
        conflict = None
        if i < n_conflicts:
            conflict = "year" if i % 2 == 0 else "place"
            if conflict == "year":
                second.approx_date = _shifted_year(
                    first.approx_date,
                    memory.life_period,
                    family,
                    ref,
                    mentioned=first.people_mentioned,
                )
                if second.approx_date is None:
                    conflict, second.approx_date = "place", first.approx_date
            if conflict == "place":
                surname = family.focal_person.split()[-1]
                while second.place == first.place:
                    second.place = make_place(rng, memory.theme, surname, family.home)
        memory.uploads.append(second)
        labels.same_event_pairs.append(
            SameEventLabel(
                family_id=family.family_id, memory_key=memory.memory_key, conflict_field=conflict
            )
        )

    # Aliases: a relative with a nickname is mentioned once by it and once by their name.
    busy = {(lbl.family_id, lbl.memory_key) for lbl in labels.same_event_pairs}
    eligible = [f for f in families if _alias_candidates(f, busy)]
    chosen = rng.sample(eligible, k=min(len(eligible), _target(rates.alias_rate, n)))
    for family in chosen:
        person, mem_alias, mem_name = rng.choice(_alias_candidates(family, busy))
        alias = person.nickname
        person.aliases = [alias]
        _mention(mem_alias.uploads[0], person, alias)
        _mention(mem_name.uploads[0], person, first_name(person))
        labels.aliases.append(
            AliasLabel(
                family_id=family.family_id,
                memory_key=mem_alias.memory_key,
                person=person.name,
                alias=alias,
            )
        )
        busy.add((family.family_id, mem_name.memory_key))

    # Near-miss pairs: a second, different memory with the same people and place, 1-2 years
    # apart. It replaces another memory so the memory count stays in range. Same-event
    # memories are never used; alias memories may be copied but never replaced.
    same = {(lbl.family_id, lbl.memory_key) for lbl in labels.same_event_pairs}
    busy |= {(lbl.family_id, lbl.memory_key) for lbl in labels.aliases}
    eligible = [f for f in families if _near_miss_source(f, same, busy, ref)]
    chosen = rng.sample(eligible, k=min(len(eligible), _target(rates.near_miss_rate, n)))
    for family in chosen:
        source, target = _near_miss_source(family, same, busy, ref)
        twin = source.uploads[0].model_copy(deep=True)
        twin.approx_date = _shifted_year(
            twin.approx_date,
            source.life_period,
            family,
            ref,
            steps=(2, -2, 1, -1),
            mentioned=twin.people_mentioned,
        )
        twin.voice_speaker = None
        target.uploads = [twin]
        target.life_period, target.theme = source.life_period, source.theme
        labels.near_miss_pairs.append(
            NearMissLabel(
                family_id=family.family_id, memory_keys=(source.memory_key, target.memory_key)
            )
        )

    # Sparse items: short notes, no date, or nobody mentioned, on otherwise plain uploads.
    busy |= same | {(lbl.family_id, k) for lbl in labels.near_miss_pairs for k in lbl.memory_keys}
    plain = [
        (f, m) for f in families for m in f.memories if (f.family_id, m.memory_key) not in busy
    ]
    total_uploads = sum(len(m.uploads) for f in families for m in f.memories)
    chosen = rng.sample(plain, k=min(len(plain), _target(rates.sparse_rate, total_uploads)))
    kinds = ["short", "no_date", "no_people"]
    for i, (family, memory) in enumerate(chosen):
        kind = kinds[i % 3]
        upload = memory.uploads[0]
        upload.sparse = kind
        if kind == "no_date":
            upload.approx_date = None
        if kind == "no_people":
            upload.people_mentioned = []
        labels.sparse_items.append(
            SparseLabel(
                family_id=family.family_id, memory_key=memory.memory_key, upload=0, kind=kind
            )
        )


def _uploaders(family: FamilySpec, ref: date) -> list[PersonSpec]:
    return [p for p in family.people if not p.is_focal and p.birth_year <= ref.year - 14]


def _shifted_year(
    approx_date: str | None,
    period: str,
    family: FamilySpec,
    ref: date,
    steps=(1, -1, 2, -2),
    mentioned: list[str] = (),
) -> str | None:
    """The same date moved by a year or two, staying in the same life period and not before
    anyone `mentioned` was born; else None."""
    year = year_of(approx_date)
    birth = next(p.birth_year for p in family.people if p.is_focal)
    earliest = max(
        (p.birth_year for p in family.people if {first_name(p), p.nickname} & set(mentioned)),
        default=0,
    )
    for step in steps:
        moved = str(year + step)
        if earliest <= year + step < ref.year and life_period(moved, birth, ref) == period:
            return moved
    return None


def _alias_candidates(
    family: FamilySpec, busy: set
) -> list[tuple[PersonSpec, MemorySpec, MemorySpec]]:
    """(person with a nickname, memory to use the alias in, another memory to use the name in).

    Memories already used by another hard case (`busy`) are skipped.
    """
    out = []
    for person in family.people:
        if person.is_focal or not person.nickname:
            continue
        dated = [
            m
            for m in family.memories
            if (year_of(m.uploads[0].approx_date) or 0) >= person.birth_year
        ]
        usable = [
            m
            for m in dated
            if m.uploads[0].uploader != person.name and (family.family_id, m.memory_key) not in busy
        ]
        if len(usable) >= 2:
            out.append((person, usable[0], usable[1]))
    return out


def _mention(upload: UploadSpec, person: PersonSpec, as_name: str) -> None:
    """Make sure `person` is mentioned in the upload, written as `as_name`."""
    names = [n for n in upload.people_mentioned if n not in (first_name(person), person.nickname)]
    upload.people_mentioned = [*names, as_name]


def _near_miss_source(
    family: FamilySpec, same: set, busy: set, ref: date
) -> tuple[MemorySpec, MemorySpec] | None:
    """A dated memory with other people in it, plus a different, unused memory to replace."""
    free = [m for m in family.memories if (family.family_id, m.memory_key) not in busy]
    sources = [m for m in family.memories if (family.family_id, m.memory_key) not in same]
    for source in sources:
        up = source.uploads[0]
        if len(up.people_mentioned) < 2 or len(source.uploads) > 1:
            continue
        if (
            _shifted_year(
                up.approx_date,
                source.life_period,
                family,
                ref,
                steps=(2, -2, 1, -1),
                mentioned=up.people_mentioned,
            )
            is None
        ):
            continue
        targets_ = [m for m in free if m is not source]
        if targets_:
            return source, targets_[-1]
    return None


# Hidden truth


def assign_truth(config: GeneratorConfig, families: list[FamilySpec]) -> list[TruthSpec]:
    """Profile and forgetting rule per family, by quota.

    Decline profiles go only to focal people at least `min_age_for_decline` old; if there are
    too few, the extra families stay healthy (the report shows the realized mix).
    `retrograde_gradient` describes losing recent memories first, a decline pattern, so it
    goes to decline families first.
    """
    rng = rng_for(config.seed, "truth")
    ref = reference_day(config)
    n = len(families)
    profiles = allocate(targets(config.profiles), n, rng)
    rules = allocate(targets(config.forgetting_rules), n, rng)
    ages = {
        f.family_id: ref.year - next(p.birth_year for p in f.people if p.is_focal) for f in families
    }
    old = [f.family_id for f in families if ages[f.family_id] >= config.min_age_for_decline]
    rng.shuffle(old)
    declines = [p for p in profiles if p != "healthy_baseline"]
    profile_of = {fid: "healthy_baseline" for fid in ages}
    for fid, profile in zip(old, declines, strict=False):
        profile_of[fid] = profile

    retro = [r for r in rules if r == "retrograde_gradient"]
    others = [r for r in rules if r != "retrograde_gradient"]
    decline_ids = [fid for fid in old if profile_of[fid] != "healthy_baseline"]
    rule_of = {}
    for fid in decline_ids:
        if retro:
            rule_of[fid] = retro.pop()
    leftover = others + retro
    rng.shuffle(leftover)
    for f in families:
        if f.family_id not in rule_of:
            rule = leftover.pop()
            if rule == "retrograde_gradient" and profile_of[f.family_id] == "healthy_baseline":
                rule = "exponential"
            rule_of[f.family_id] = rule
    return [
        TruthSpec(
            family_id=f.family_id,
            profile=profile_of[f.family_id],
            forgetting_rule=rule_of[f.family_id],
        )
        for f in families
    ]
