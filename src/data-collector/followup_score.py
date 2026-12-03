"""Rule-based draft scores for one follow-up call: segment it into memories, score each one.

A call transcript has word timestamps but no speaker labels (interviewer and participant are
mixed). The rules lean on the interviewer script (docs/collection/followup_session.md):

- a memory starts where the interviewer shows a photo ("what comes to mind", "next one", ...);
- a hint is an interviewer line that gives a fact ("this was at", "you were there with", ...);
- the resonance question is "how strongly did that one come back"; the answer follows it.

Each segment is matched to one of the participant's 5 memories by which memory's verified facts
(place, people, date, description words) it mentions most; the photo order is the segment
order. Scores are drafts (`scored_by: rules`): a person confirms every row in review.csv.
"""

import itertools
import re
from difflib import SequenceMatcher
from pathlib import Path

import yaml

# Phrases the interviewer uses to show the next photo, to give a hint, and to ask resonance.
PROMPT_PATTERNS = (
    r"what comes to mind",
    r"what do you remember",
    r"(?:next|first|last|final|second|third|fourth|fifth) (?:one|photo|picture|image|pic)",
    r"\bnext (?:is|up)\b",
    r"tell me (?:about|what)",
)
# Only second-person or explicit hint phrases: without speaker labels, "this was at ..." is
# far more often the participant describing the photo than the interviewer's level-1 hint.
HINT_PATTERNS = (
    r"\bhint\b",
    r"you were (?:there )?with\b",
    r"you (?:went|were) (?:to|at|in)\b",
)
# The participant reading their own written notes aloud ("according to the description").
SAW_NOTES = (
    r"according to (?:the|my) (?:description|date|notes)|the description|it says"
    r"|(?:date|it) (?:is|was|s) (?:not )?listed"
)
RESONANCE_QUESTION = r"how strongly|a lot,? some,? or a little"
RESONANCE_ANSWERS = (("a lot", "high"), ("some", "medium"), ("a little", "low"))
MONTHS = (
    "january february march april may june july august september october november december"
).split()
STOP = set(
    """a about after again all also am an and any are as at be because been before being but by
    can could did do does doing down during each few for from further had has have having he her
    here hers him his how i if in into is it its just me more most my no nor not now of off on
    once only or other our out over own same she should so some such than that the their them
    then there these they this those through to too under until up very was we were what when
    where which while who whom why will with would you your yours me myself people involved
    description location age date time like really went got go going one two get also thing
    things lot kind sort yeah um uh okay oh well me mine us it's i'm we're""".split()
)
CSV_FIELDS = (
    "family_id",
    "memory_index",
    "order_shown",
    "segment_start_s",
    "segment_end_s",
    "hint_level",
    "outcome",
    "resonance",
    "response_latency_ms",
    "facts_total",
    "facts_recalled",
    "new_details",
    "new_detail_texts",
    "links_to_other_memories",
    "linked_memory_indexes",
    "saw_notes",
    "scored_by",
    "confidence",
    "confirmed",
    "reviewer_note",
)
LABEL = re.compile(r"^\s*(description|people involved|location|age|date/time|date|time)\s*:", re.I)


def norm(text: str) -> str:
    """Lower case, letters/digits/apostrophes only, single spaces."""
    text = re.sub(r"'s\b", "", text.lower())  # possessives: "robin's" -> "robin"
    return " ".join(re.sub(r"[^a-z0-9' ]+", " ", text).split())


def content_words(text: str) -> set[str]:
    """Words that can identify a memory: not stop words, at least 3 letters."""
    return {w for w in norm(text).split() if w not in STOP and len(w) >= 3}


def load_memories(family_dir: Path) -> list[dict]:
    """The participant's 5 memories, with their verified facts, from the pilot manifest.

    Only family-supplied fields are used: the written notes, date, place and people.
    `index` is the item's position in the manifest, 1-based (its external_ref is index - 1).
    Items without `consent: true` are skipped, as the collector's loader drops them.
    Each memory also carries the family's `allow_external_models` consent (default False).
    """
    manifest = yaml.safe_load((family_dir / "manifest.yaml").read_text())
    focal = manifest["focal_person"]["name"].split()[0].lower()
    memories = []
    for i, item in enumerate(manifest["items"], start=1):
        if item.get("consent") is not True:
            continue  # after enumerate, so index still matches external_ref
        description = " ".join(
            LABEL.sub("", line) for line in item["notes"].splitlines() if line.strip()
        )
        people = [p for p in item.get("people_mentioned", []) if p.split()[0].lower() != focal]
        memories.append(
            {
                "index": i,
                "notes": item["notes"],
                "description": description,
                "place": item.get("place"),
                "people": people,
                "date": item.get("approx_date"),
                # The family's consent to external models (OpenAI); absent means no.
                "allow_external_models": manifest.get("allow_external_models") is True,
            }
        )
    return memories


def fact_units(memory: dict) -> list[dict]:
    """The memory's verified facts as countable units: date, place, each person, and "what".

    Each unit has the words that show it was recalled. "what" (the description) counts as
    recalled when one (short descriptions) or two of its content words come back.
    """
    units = []
    if memory["date"]:
        # str(): YAML reads an unquoted 2019-07-15 as a datetime.date.
        date = str(memory["date"])
        year, *rest = date.split("-")
        words = {year} | ({MONTHS[int(rest[0]) - 1]} if rest else set())
        units.append({"kind": "when", "label": date, "words": words, "need": 1})
    if memory["place"]:
        units.append(
            {
                "kind": "where",
                "label": memory["place"],
                "words": content_words(memory["place"]),
                "need": 1,
            }
        )
    for person in memory["people"]:
        units.append(
            {"kind": "who", "label": person, "words": {norm(person).split()[0]}, "need": 1}
        )
    what = content_words(memory["description"]) - {w for u in units for w in u["words"]}
    if what:
        need = 1 if len(what) <= 3 else 2
        units.append({"kind": "what", "label": "description", "words": what, "need": need})
    return [u for u in units if u["words"]]


def heard(word: str, spoken: set[str]) -> bool:
    """True if `word` was said, allowing transcription misspellings of longer words (names)."""
    if word in spoken:
        return True
    return len(word) >= 5 and any(
        len(s) >= 4 and SequenceMatcher(None, word, s).ratio() >= 0.8 for s in spoken
    )


def matched(words: set[str], spoken: set[str]) -> int:
    """How many of `words` were said."""
    return sum(heard(w, spoken) for w in words)


def recalled_units(units: list[dict], spoken: set[str]) -> list[dict]:
    """Units whose words appear (enough of them) in the spoken word set."""
    return [u for u in units if matched(u["words"], spoken) >= u["need"]]


# Transcript helpers


def word_list(call: dict) -> list[dict]:
    """Every word of the call in order: {"t": start s, "end": end s, "w": normalized word}."""
    return [
        {"t": w["start"], "end": w["end"], "w": norm(w["word"])}
        for s in call["segments"]
        for w in s["words"]
        if norm(w["word"])
    ]


def find_phrases(words: list[dict], patterns: tuple[str, ...] | str) -> list[tuple[float, float]]:
    """(start, end) time of each match of any pattern in the running word stream."""
    text, starts = "", []
    for w in words:
        starts.append(len(text))
        text += w["w"] + " "
    pattern = "|".join(patterns) if isinstance(patterns, tuple) else patterns
    hits = []
    for m in re.finditer(pattern, text):
        first = max(i for i, s in enumerate(starts) if s <= m.start())
        last = max(i for i, s in enumerate(starts) if s < m.end())
        hits.append((words[first]["t"], words[last]["end"]))
    return hits


def split_segments(words: list[dict], n: int) -> list[tuple[float, float]]:
    """Cut the call into n memory segments at photo prompts.

    Prompts closer than 20 s to the previous one belong to the same photo. If the script
    anchors give fewer than n starts, the longest segments are halved until there are n.
    """
    end = words[-1]["end"] if words else 0.0
    starts: list[float] = []
    for t, _ in find_phrases(words, PROMPT_PATTERNS):
        if not starts or t - starts[-1] > 20:
            starts.append(t)
    if len(starts) > n:  # keep the n prompts that open the longest stretches
        gaps = [(b - a, a) for a, b in zip(starts, [*starts[1:], end], strict=True)]
        starts = sorted(a for _, a in sorted(gaps, reverse=True)[:n])
    starts = starts or [0.0]
    while len(starts) < n:
        bounds = [*starts, end]
        i = max(range(len(starts)), key=lambda k: bounds[k + 1] - bounds[k])
        starts.insert(i + 1, (bounds[i] + bounds[i + 1]) / 2)
    return list(zip(starts, [*starts[1:], end], strict=True))


def assign(segment_words: list[set[str]], memories: list[dict]) -> list[int]:
    """Memory position for each segment, maximizing total matched fact words (each used once)."""
    scores = [
        [sum(matched(u["words"], spoken) for u in fact_units(m)) for m in memories]
        for spoken in segment_words
    ]
    best = max(
        itertools.permutations(range(len(memories)), len(segment_words)),
        key=lambda perm: (
            sum(scores[s][m] for s, m in enumerate(perm)),
            -sum(abs(s - m) for s, m in enumerate(perm)),
        ),
    )
    return list(best)


def fact_latency_ms(words: list[dict], fact_words: set[str]) -> int | None:
    """Milliseconds from the segment's first word to the first word naming a verified fact."""
    first = next((w for w in words if any(heard(f, {w["w"]}) for f in fact_words)), None)
    return int((first["t"] - words[0]["t"]) * 1000) if first else None


def score_segment(words: list[dict], memory: dict, others: list[dict]) -> dict:
    """Draft score for one memory from the words of its segment (rules only)."""
    units = fact_units(memory)
    hints = []
    for t, _ in find_phrases(words, HINT_PATTERNS):
        if not hints or t - hints[-1][0] > 8:  # phrases in one breath are one hint
            hints.append((t, t))
    first_hint = hints[0][0] if hints else float("inf")
    asked = find_phrases(words, RESONANCE_QUESTION)
    answer_from = asked[-1][1] if asked else float("inf")
    before_hint = {w["w"] for w in words if w["t"] < min(first_hint, answer_from)}
    spoken = {w["w"] for w in words if w["t"] < answer_from}
    unaided_units = recalled_units(units, before_hint)
    all_units = recalled_units(units, spoken)
    kinds_unaided = {u["kind"] for u in unaided_units}
    kinds_all = {u["kind"] for u in all_units}
    n_hints = len(hints)
    # Protocol: recalled = at least 2 of where/who/when/what. Fewer facts recorded -> need fewer.
    need = min(2, len({u["kind"] for u in units}))
    if len(kinds_unaided) >= need:
        outcome, level = "unaided", 0
    elif n_hints and len(kinds_all) >= need:
        outcome, level = "hinted", min(n_hints, 3)
    else:
        outcome, level = "missed", min(n_hints, 3)
    fact_words = {w for u in units for w in u["words"]}
    latency = fact_latency_ms(words, fact_words)
    linked = [
        o["index"]
        for o in others
        if recalled_units([u for u in fact_units(o) if u["kind"] in ("who", "where")], spoken)
        and not (
            {w for u in fact_units(o) if u["kind"] in ("who", "where") for w in u["words"]}
            <= fact_words
        )
    ]
    return {
        "hint_level": level,
        "outcome": outcome,
        "resonance": resonance_answer(words, answer_from),
        "response_latency_ms": latency,
        "facts_total": len(units),
        "facts_recalled": len(all_units),
        "new_details": 0,
        "new_detail_texts": "",
        "links_to_other_memories": len(linked),
        "linked_memory_indexes": " ".join(map(str, linked)),
        "saw_notes": "yes" if find_phrases(words, SAW_NOTES) else "no",
        "scored_by": "rules",
        "confidence": "low" if outcome != "unaided" or not asked else "medium",
    }


def resonance_answer(words: list[dict], after: float) -> str:
    """high/medium/low from the first answer phrase within 15 s after the question, else ''."""
    answer = " ".join(w["w"] for w in words if after <= w["t"] <= after + 15)
    found = [(answer.find(p), level) for p, level in RESONANCE_ANSWERS if p in answer]
    # "a little" contains no "a lot"/"some", but check longer phrases at the same spot first
    return min(found)[1] if found else ""


def draft_call(call: dict, memories: list[dict]) -> dict:
    """Segment one call and score every memory; rows are in memory order."""
    words = word_list(call)
    bounds = split_segments(words, len(memories))
    seg_words = [[w for w in words if a <= w["t"] < b] for a, b in bounds]
    order = assign([{w["w"] for w in sw} for sw in seg_words], memories)
    rows = []
    for shown, (mem_pos, (a, b), sw) in enumerate(zip(order, bounds, seg_words, strict=True), 1):
        memory = memories[mem_pos]
        others = [m for m in memories if m is not memory]
        rows.append(
            {
                "family_id": call["pilot_id"],
                "memory_index": memory["index"],
                "order_shown": shown,
                "segment_start_s": round(a, 2),
                "segment_end_s": round(b, 2),
                **score_segment(sw, memory, others),
                "confirmed": "",
                "reviewer_note": "",
                "notes_text": " ".join(memory["notes"].split()),
            }
        )
    rows.sort(key=lambda r: r["memory_index"])
    return {"pilot_id": call["pilot_id"], "rows": rows}


def excerpt(call: dict, start: float, end: float) -> str:
    """The transcript text between two times, with [mm:ss] marks per transcript segment."""
    parts = []
    for s in call["segments"]:
        if s["end"] > start and s["start"] < end:
            parts.append(f"[{int(s['start'] // 60):02d}:{int(s['start'] % 60):02d}] {s['text']}")
    return "\n".join(parts)


def review_markdown(drafts: list[dict], calls: list[dict]) -> str:
    """The human review sheet: per memory, its verified facts, the excerpt and the draft."""
    by_id = {c["pilot_id"]: c for c in calls}
    out = [
        "# Follow-up review sheet (private: never commit or upload)\n",
        "For each memory: read the excerpt, check the draft against the rubric, and edit the",
        "same row in review.csv. Set `confirmed` to `yes` on every row you have checked.",
        "Rubric: recalled = at least 2 of where/who/when/what, none contradicting the notes.",
        "unaided = recalled before any hint; hinted = recalled after 1-3 hints; missed = not",
        "recalled; incorrect = a key fact confidently wrong. hint_level = hints given before",
        "recall (or the last level reached). resonance from the 'how strongly' answer.",
        "response_latency_ms = photo prompt to the first specific fact.",
        "new_detail_texts: details not in the notes, separated by ';'. links: other memories",
        "(by memory number) the person brought up.\n",
    ]
    check = [
        f"{r['family_id']} memory {r['memory_index']} ({r['outcome']}, {r['confidence']})"
        for d in drafts
        for r in d["rows"]
        if r["confidence"] != "high" or r["outcome"] in ("hinted", "incorrect", "missed")
    ]
    out.append("Names in transcripts come from speech-to-text: a misspelled name is not a")
    out.append("contradiction. 'incorrect' needs a clearly different place, person or time.\n")
    out.append(f"**Check these first ({len(check)}):** " + "; ".join(check) + "\n")
    for d in drafts:
        call = by_id[d["pilot_id"]]
        out.append(f"\n## {d['pilot_id']}  (call length {call['duration_s'] / 60:.1f} min)\n")
        for r in sorted(d["rows"], key=lambda r: r["order_shown"]):
            out.append(
                f"\n### {d['pilot_id']} memory {r['memory_index']} (shown {r['order_shown']})\n"
            )
            out.append(
                f"**Draft ({r['scored_by']}, {r['confidence']}):** outcome `{r['outcome']}`, "
                f"hint {r['hint_level']}, resonance `{r['resonance'] or '?'}`, "
                f"latency {r['response_latency_ms']} ms, facts {r['facts_recalled']}/"
                f"{r['facts_total']}, new details {r['new_details']}, "
                f"links {r['links_to_other_memories']} ({r['linked_memory_indexes']})"
            )
            if r.get("rationale"):
                out.append(f"\n*Why:* {r['rationale']}")
            if r.get("facts_detail"):
                marks = ", ".join(
                    f"{f['fact']} [{'x' if f['recalled'] else ' '}]" for f in r["facts_detail"]
                )
                out.append(f"\n*Verified facts recalled [x]:* {marks}")
            if r.get("new_detail_texts"):
                out.append(f"\n*New details:* {r['new_detail_texts']}")
            out.append(f"\n**Notes (verified):** {r.get('notes_text', '')}\n")
            out.append("```\n" + excerpt(call, r["segment_start_s"], r["segment_end_s"]) + "\n```")
    return "\n".join(out) + "\n"
