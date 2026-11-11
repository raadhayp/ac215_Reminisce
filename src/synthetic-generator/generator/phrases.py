"""Phrase banks for the template writer (mock mode) and place names for the planner.

Each theme lists the life periods it fits, venue templates for the place field, and short
sentence templates. The template writer picks from these with a seeded random stream, so
the same seed always gives the same text, but different families get different sentences.

Slots filled by the writer:
    {ref}     how the uploader refers to the focal person ("Mom", "Grandpa", "Helen")
    {subj} {obj} {pos}   the focal person's pronouns (she/her/her)
    {other}   another person mentioned in the memory (a first name or an alias)
    {when}    "in July 1972", "in 1972", "in the 1970s" (templates with {when} are skipped
              for undated memories)
    {city}    the city part of the place; {dish} a dish from the family's culture
    {age}     the focal person's age at the time
Venue templates use {city} and {surname}.
"""

from dataclasses import dataclass

ALL = ("childhood", "young_adult", "midlife", "recent")
ADULT = ("young_adult", "midlife", "recent")


@dataclass(frozen=True)
class Theme:
    periods: tuple[str, ...]
    venues: tuple[str, ...]
    captions: tuple[str, ...]
    openers: tuple[str, ...]
    details: tuple[str, ...]
    scenes: tuple[str, ...]  # photo prompt fragments: no names, no text in the image


THEMES: dict[str, Theme] = {
    "holidays": Theme(
        periods=ALL,
        venues=("{surname} family home", "the old house on Maple Street", "{city} town square"),
        captions=(
            "Holiday at the {surname} house",
            "{ref} and the holiday table",
            "The year it snowed for the holidays",
            "Lights on the porch",
        ),
        openers=(
            "{ref} hosted the whole family for the holidays {when}.",
            "This is the holiday {when} when everyone crowded into one small kitchen.",
            "{when_cap}, {ref} spent the holidays surrounded by cousins and neighbors.",
        ),
        details=(
            "{other} burned the first batch of {dish} and nobody let {obj} forget it.",
            "There were more people than chairs, so the kids ate on the stairs.",
            "{ref} wore a sweater {subj} had knitted {obj}self that autumn.",
            "{other} played cards with {ref} until long after midnight.",
            "Someone strung paper lanterns across the yard.",
            "The table had {dish}, bread from the corner bakery and far too many desserts.",
        ),
        scenes=(
            "a crowded family dinner table decorated for a holiday",
            "relatives gathered around a living room with string lights",
            "children opening small wrapped gifts on a rug",
        ),
    ),
    "work": Theme(
        periods=ADULT,
        venues=(
            "{city} General Hospital",
            "the {surname} hardware store",
            "{city} Public Library",
            "the textile mill outside {city}",
            "a downtown office in {city}",
        ),
        captions=(
            "{ref}'s first day on the job",
            "{ref} at work",
            "The retirement party",
            "Twenty years at the same desk",
        ),
        openers=(
            "{when_cap}, {ref} started the job {subj} kept for most of {pos} life.",
            "This photo is from {ref}'s workplace {when}.",
            "{ref} retired {when}, and the whole staff came to say goodbye.",
        ),
        details=(
            "{ref} took the early bus every morning and was never late.",
            "{other} visited {obj} at work and remembers the smell of coffee and machine oil.",
            "Coworkers signed a card that {ref} still keeps in a drawer.",
            "{ref} trained half the new hires, and {other} says they all called {obj} boss.",
            "{subj_cap} saved part of every paycheck in a coffee tin.",
            "There was a cake shaped like the building, which {other} thought was very funny.",
        ),
        scenes=(
            "a person at a busy workbench with tools and paperwork",
            "coworkers posing in front of a small storefront",
            "an office farewell party with a sheet cake and balloons",
        ),
    ),
    "migration": Theme(
        periods=("childhood", "young_adult", "midlife"),
        venues=(
            "the international airport in {city}",
            "the bus station in {city}",
            "a first apartment in {city}",
            "the federal building in {city}",
        ),
        captions=(
            "Arriving in {city}",
            "{ref}'s first winter here",
            "The first apartment",
            "Two suitcases and a phone number",
        ),
        openers=(
            "{ref} arrived in {city} {when} with two suitcases and an address on a card.",
            "This is from the first months after {ref} moved to {city} {when}.",
            "{when_cap}, {ref} left home and started over in {city}.",
        ),
        details=(
            "{other} met {obj} at the station and did not recognize {obj} at first.",
            "{ref} learned the bus routes before {subj} learned the street names.",
            "The first apartment had one window and a radiator that clanked all night.",
            "{subj_cap} cooked {dish} on a hot plate to feel at home.",
            "{other} helped {obj} fill out the paperwork at the kitchen table.",
            "{ref} wrote letters home every Sunday and kept the carbon copies.",
        ),
        scenes=(
            "a young traveler with two suitcases at a station platform",
            "a small sparsely furnished apartment with a hot plate",
            "a family standing outside a brick apartment building in winter coats",
        ),
    ),
    "school": Theme(
        periods=("childhood", "young_adult"),
        venues=(
            "{city} Elementary School",
            "{city} High School",
            "the state university near {city}",
            "a one-room schoolhouse outside {city}",
        ),
        captions=(
            "{ref}'s school photo",
            "Graduation day",
            "The science fair",
            "First day of school",
        ),
        openers=(
            "{ref} was {age} in this picture, taken at school {when}.",
            "This is {ref}'s graduation {when}.",
            "{when_cap}, {ref} started at a new school in {city}.",
        ),
        details=(
            "{subj_cap} won second prize for a model volcano that leaked onto the table.",
            "{other} sat next to {obj} in class and copied {pos} spelling homework.",
            "{ref} walked two miles each way and says the walk was the best part.",
            "The teacher wrote that {ref} talked too much but read everything.",
            "{other} was in the audience and cheered louder than anyone.",
            "{ref} still remembers the smell of chalk and floor wax.",
        ),
        scenes=(
            "a classroom with wooden desks and a chalkboard",
            "a student in a cap and gown holding a diploma outdoors",
            "children lined up for a class photo on school steps",
        ),
    ),
    "sport": Theme(
        periods=ALL,
        venues=(
            "{city} Memorial Field",
            "the community pool in {city}",
            "a park in {city}",
            "the lake outside {city}",
        ),
        captions=(
            "The championship game",
            "{ref} on the team",
            "Race day",
            "Saturday morning practice",
        ),
        openers=(
            "{ref} played on a local team {when}.",
            "This is the big game {when}, the one {ref} still talks about.",
            "{when_cap}, {ref} ran {pos} first race.",
        ),
        details=(
            "{other} kept score in a notebook and still has the pages.",
            "{ref} scored the last point and the whole bench ran onto the field.",
            "It rained so hard that the coach almost called it off.",
            "{subj_cap} wore borrowed shoes that were a size too big.",
            "{other} drove the team there in a van with no heat.",
            "Afterwards everyone went out for ice cream.",
        ),
        scenes=(
            "a youth sports team posing with a trophy on a field",
            "runners crossing a finish line on a sunny road",
            "swimmers at the edge of a community pool",
        ),
    ),
    "music": Theme(
        periods=ALL,
        venues=(
            "the community center in {city}",
            "{surname} family home",
            "a church hall in {city}",
            "an outdoor bandstand in {city}",
        ),
        captions=(
            "{ref} on stage",
            "The recital",
            "Dancing in the kitchen",
            "The band in the garage",
        ),
        openers=(
            "{ref} performed in front of a crowd for the first time {when}.",
            "{when_cap}, {ref} played in a small band with friends.",
            "This is the recital {when}.",
        ),
        details=(
            "{other} sat in the front row and clapped in the wrong places.",
            "{ref} practiced the same song every evening for a month.",
            "The piano was out of tune but nobody seemed to mind.",
            "{subj_cap} sang an old song from home and people joined in.",
            "{other} recorded it on a cassette that later got lost.",
            "Everyone danced in the kitchen once the guests left.",
        ),
        scenes=(
            "a performer on a small stage with a microphone",
            "a group of friends with guitars in a garage",
            "people dancing in a warmly lit kitchen",
        ),
    ),
    "food": Theme(
        periods=ALL,
        venues=(
            "{surname} family home",
            "the family restaurant in {city}",
            "the market in {city}",
            "a backyard in {city}",
        ),
        captions=(
            "{ref}'s famous {dish}",
            "Cooking with {ref}",
            "Sunday dinner",
            "The market trip",
        ),
        openers=(
            "{ref} taught the family to make {dish} {when}.",
            "This is Sunday dinner {when}, with {ref} at the stove.",
            "{when_cap}, {ref} cooked for forty people at a family party.",
        ),
        details=(
            "{other} was allowed to stir but never to add the salt.",
            "The recipe was never written down, so everyone remembers it differently.",
            "{ref} sent leftovers home with every guest.",
            "{subj_cap} bargained at the market for the best ingredients.",
            "{other} still makes {dish} the same way every year.",
            "The kitchen was so hot that they opened every window.",
        ),
        scenes=(
            "a home cook stirring a large pot in a busy kitchen",
            "a long table of shared dishes in a backyard",
            "an outdoor market stall with fresh produce",
        ),
    ),
    "loss": Theme(
        periods=ADULT,
        venues=("a church in {city}", "the cemetery in {city}", "{surname} family home"),
        captions=("Remembering a friend", "The last visit", "The memorial", "Saying goodbye"),
        openers=(
            "{when_cap}, the family said goodbye to someone {ref} loved.",
            "This photo was taken at a memorial {when}.",
            "{ref} lost a close friend {when}, and this was the last picture of them together.",
        ),
        details=(
            "{other} stood next to {ref} the whole afternoon.",
            "People shared stories and some of them were very funny.",
            "{ref} kept a framed photo by the window for years after.",
            "{subj_cap} planted a tree in the yard to remember.",
            "{other} read a short poem that {ref} had picked.",
            "Neighbors brought food for a week.",
        ),
        scenes=(
            "people in dark clothes standing together outdoors on a gray day",
            "a framed photograph and flowers on a small table",
            "a young tree being planted in a backyard",
        ),
    ),
    "wedding": Theme(
        periods=ADULT,
        venues=(
            "St. Mary's Church, {city}",
            "a banquet hall in {city}",
            "{surname} family home",
            "the city hall in {city}",
        ),
        captions=("The wedding", "{ref} dancing at the wedding", "Wedding day", "The cake"),
        openers=(
            "This is the wedding {when}.",
            "{when_cap}, the whole family gathered for a wedding in {city}.",
            "{ref} danced at the wedding {when} until {pos} shoes came off.",
        ),
        details=(
            "{other} gave a toast and forgot half of it.",
            "It rained in the morning and cleared up right before the ceremony.",
            "The cake leaned to one side and became a family joke.",
            "{ref} wore a dress that {other} borrowed again years later.",
            "The band played until the hall manager turned on the lights.",
            "{other} caught the bouquet and blushed for the rest of the night.",
        ),
        scenes=(
            "a wedding couple cutting a tiered cake in a banquet hall",
            "guests dancing at an evening wedding reception",
            "a wedding party on church steps throwing rice",
        ),
    ),
    "new_baby": Theme(
        periods=ADULT,
        venues=("{city} General Hospital", "{surname} family home", "a hospital in {city}"),
        captions=("A new baby", "{ref} meets the baby", "The first photo", "Welcome home"),
        openers=(
            "{when_cap}, {ref} held a new baby in the family for the first time.",
            "This is the day the baby came home {when}.",
            "A new baby arrived {when}, and {ref} was the first visitor.",
        ),
        details=(
            "{other} says the baby stopped crying the moment {ref} picked it up.",
            "{ref} brought a hand-knitted blanket in yellow wool.",
            "Everyone argued about who the baby looked like.",
            "{subj_cap} sang the same lullaby {pos} own mother used to sing.",
            "{other} took about a hundred pictures that day.",
            "The nurses let the whole family crowd into the small room.",
        ),
        scenes=(
            "an adult gently holding a newborn wrapped in a yellow blanket",
            "a family crowded around a hospital bed with a newborn",
            "a small nursery with a wooden crib",
        ),
    ),
    "travel": Theme(
        periods=ALL,
        venues=(
            "a beach near {city}",
            "the national park outside {city}",
            "a road trip from {city}",
            "the train station in {city}",
        ),
        captions=(
            "The road trip",
            "{ref} at the beach",
            "Camping by the lake",
            "The trip we still talk about",
        ),
        openers=(
            "{ref} went on a long trip with family {when}.",
            "This is the summer road trip {when}.",
            "{when_cap}, {ref} saw the ocean for the first time.",
        ),
        details=(
            "The car broke down twice and {other} fixed it with a coat hanger.",
            "{ref} collected shells in a coffee can.",
            "They slept in a tent that leaked on the second night.",
            "{other} kept a diary of every meal on the trip.",
            "{subj_cap} got sunburned on the first day and laughed about it.",
            "They sang the same three songs for hundreds of miles.",
        ),
        scenes=(
            "a family standing next to a station wagon on a scenic road",
            "people on a sandy beach with a striped umbrella",
            "a tent pitched beside a lake at dusk",
        ),
    ),
    "home": Theme(
        periods=ALL,
        venues=(
            "{surname} family home",
            "the first house in {city}",
            "an apartment in {city}",
            "the backyard garden in {city}",
        ),
        captions=("The house on the hill", "{ref}'s garden", "Moving day", "The front porch"),
        openers=(
            "{ref} moved into a new home {when}.",
            "This is the house {when}, the one everyone still calls home.",
            "{when_cap}, {ref} planted the garden behind the house.",
        ),
        details=(
            "{other} carried boxes all day and fell asleep on the floor.",
            "{ref} painted the kitchen a bright yellow that nobody else liked.",
            "The porch swing creaked, and {ref} refused to fix it.",
            "{subj_cap} grew tomatoes and gave most of them away.",
            "{other} remembers the creaky third step on the stairs.",
            "The neighbors came over with a pie the first evening.",
        ),
        scenes=(
            "a modest house with a front porch and a swing",
            "a backyard vegetable garden with tomato plants",
            "people carrying moving boxes into a small house",
        ),
    ),
}

CLOSERS = (
    "{ref} still smiles when this photo comes out.",
    "It is one of the stories the family tells most often.",
    "{other} brought it up again at the last family dinner.",
    "Whenever someone mentions it, {ref} tells the story a little differently.",
    "We keep this picture on the fridge.",
    "{ref} says it was one of the best days {subj} can remember.",
    "Nobody remembers who took the picture.",
    "{other} asked for a copy of this photo years later.",
)

SHORT_NOTES = (
    "{ref} at {city}.",
    "{ref}, a long time ago.",
    "Found this in a box. {ref} again.",
    "Old photo of {ref}.",
    "{ref} with the family, years ago.",
)

FILLERS = ("um,", "uh,", "like,", "so,", "you know,", "hmm,")
VOICE_OPENERS = (
    "Um, so this one is {caption}.",
    "Okay, so... this is {caption}.",
    "Uh, this is the photo from {caption}, I think.",
    "So, um, {caption}.",
)
VOICE_CLOSERS = ("Yeah. That's the one.", "Anyway... yeah.", "I love this one.", "So, yeah.")

# Clinical or diagnostic wording that must never appear in generated text. "patient" is
# deliberately not here: families write "she was so patient", and nurses tell work stories
# about their patients; neither is a claim about anyone's health. (The first real v2 run
# dropped a nurse's family for it.)
CLINICAL_TERMS = (
    "dementia",
    "alzheimer*",
    "diagnos*",
    "cognitive decline",
    "cognitive impairment",
    "memory loss",
    "symptom*",
    "prognos*",
    "neurolog*",
    "disorder*",
    "disease*",
    "mci",
)
