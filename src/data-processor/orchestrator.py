"""The processor's database layer: load an upload, run the steps, write the results.

One "upload" is a photo plus any voice note attached to it (child media items), or a
standalone voice note. Each upload is processed in one transaction while holding a
per-family advisory lock, so a failure leaves no half-written event and two uploads of the
same family never link events at the same time. A failure marks the item `failed` with the
error and the batch moves on.
"""

import json
import logging
import uuid

import psycopg
from pgvector import Vector

import models
from reminisce_common import chunks, db
from reminisce_common.config import get_settings
from reminisce_common.dates import REF_DATE, date_precision, life_period
from reminisce_common.embeddings import embed
from reminisce_common.logging import log, log_step
from reminisce_common.schemas import Fact, FamilyNotes, SceneDescription, Transcript
from reminisce_common.storage import local_path
from steps import chunk, describe, extract, link, media_check, photo_hash, resolve, transcribe


def _family_people(conn: psycopg.Connection, family_id: str) -> list[resolve.Candidate]:
    """This family's people as resolver candidates."""
    rows = db.fetch_all(
        conn,
        """SELECT id, canonical_name, aliases, relationship_to_focal FROM people
           WHERE family_id = %(family_id)s ORDER BY created_at, canonical_name""",
        family_id=family_id,
    )
    return [
        resolve.Candidate(
            str(r["id"]), r["canonical_name"], tuple(r["aliases"]), r["relationship_to_focal"]
        )
        for r in rows
    ]


def _focal_birth_year(conn: psycopg.Connection, family_id: str) -> int | None:
    """Birth year of the family's focal person, or None."""
    row = db.fetch_one(
        conn,
        "SELECT birth_year FROM people WHERE family_id = %(family_id)s AND is_focal",
        family_id=family_id,
    )
    return row["birth_year"] if row else None


def _set_status(
    conn: psycopg.Connection, family_id: str, ids: list[str], status: str, error: str | None = None
) -> None:
    """Set the processing status (and error text) of media items."""
    db.execute(
        conn,
        """UPDATE media_items SET status = %(status)s, error = %(error)s, updated_at = now()
           WHERE family_id = %(family_id)s AND id = ANY(%(ids)s::uuid[])""",
        family_id=family_id,
        ids=ids,
        status=status,
        error=error,
    )


def _allows_external_models(conn: psycopg.Connection, family_id: str) -> bool:
    """Has this family consented to external model APIs? (No row or no consent -> False.)"""
    row = db.fetch_one(
        conn,
        "SELECT allow_external_models FROM families WHERE id = %(family_id)s",
        family_id=family_id,
    )
    return bool(row and row["allow_external_models"])


def resolve_mentions(
    conn: psycopg.Connection,
    family_id: str,
    mentions: list[str],
    logger: logging.Logger,
    item_id: str,
) -> dict[str, str]:
    """Map each name mention to a person id, creating unconfirmed people when needed."""
    people = _family_people(conn, family_id)
    resolved: dict[str, str] = {}
    for mention in mentions:
        if not mention.strip() or mention in resolved:
            continue
        result = resolve.resolve(mention, people)
        if result.person_id:
            resolved[mention] = result.person_id
            person = next(p for p in people if p.id == result.person_id)
            # Record real name variants ("Grandpa Joe"), not the plain first name ("Grace").
            trivial = (
                resolve.normalize(mention) == resolve.normalize(person.canonical_name).split()[0]
            )
            if result.rule != "exact" and not trivial:
                db.execute(
                    conn,
                    """UPDATE people SET aliases = array_append(aliases, %(alias)s)
                       WHERE family_id = %(family_id)s AND id = %(id)s
                         AND NOT (%(alias)s = ANY(aliases))""",
                    family_id=family_id,
                    id=result.person_id,
                    alias=mention.strip(),
                )
                log(
                    logger,
                    f"merged a name variant into person {result.person_id} ({result.rule})",
                    item_id=item_id,
                    step="resolve",
                )
        elif result.rule == "kinship_only":
            log(logger, "skipped a kinship-only mention", item_id=item_id, step="resolve")
        else:
            row = db.execute(
                conn,
                """INSERT INTO people (family_id, canonical_name, needs_confirmation)
                   VALUES (%(family_id)s, %(name)s, true)
                   ON CONFLICT (family_id, canonical_name) DO UPDATE SET
                       canonical_name = EXCLUDED.canonical_name
                   RETURNING id""",
                family_id=family_id,
                name=resolve.display_name(mention),
            )
            resolved[mention] = str(row["id"])
            people = _family_people(conn, family_id)
            log(
                logger,
                f"created unconfirmed person {row['id']} ({result.rule})",
                item_id=item_id,
                step="resolve",
            )
    return resolved


rebuild_chunk = chunks.rebuild_chunk  # shared with the api-service


def _candidates(
    conn: psycopg.Connection, family_id: str, vector: list[float], include: list[str] = ()
) -> list[link.EventCandidate]:
    """The 5 most similar events, plus any events in `include` (e.g. same-photo events)."""
    rows = db.fetch_all(
        conn,
        """SELECT mc.event_id, 1 - (mc.embedding <=> %(vec)s) AS similarity, e.approx_date,
                  COALESCE(array_agg(ep.person_id) FILTER (WHERE ep.person_id IS NOT NULL),
                           '{}') AS person_ids
           FROM memory_chunks mc
           JOIN memory_events e ON e.id = mc.event_id
           LEFT JOIN event_people ep ON ep.event_id = mc.event_id
           WHERE mc.family_id = %(family_id)s
           GROUP BY mc.event_id, mc.embedding, e.approx_date
           ORDER BY (mc.event_id = ANY(%(include)s::uuid[])) DESC, mc.embedding <=> %(vec)s
           LIMIT 5 + cardinality(%(include)s::uuid[])""",
        family_id=family_id,
        vec=Vector(vector),
        include=list(include),
    )
    rows = sorted(rows, key=lambda r: -r["similarity"])
    return [
        link.EventCandidate(
            str(r["event_id"]),
            float(r["similarity"]),
            r["approx_date"],
            frozenset(str(p) for p in r["person_ids"]),
        )
        for r in rows
    ]


def _insert_facts(
    conn: psycopg.Connection,
    family_id: str,
    event_id: str,
    media_id: str,
    uploader_id: str | None,
    facts: list[Fact],
    run_id: str | None,
) -> list[str]:
    """Insert facts for one event; returns the new fact ids in input order."""
    ids = []
    for fact in facts:
        row = db.execute(
            conn,
            """INSERT INTO facts (family_id, event_id, media_item_id, field, value, source,
                                  source_person_id, verified, pipeline_run_id)
               VALUES (%(family_id)s, %(event)s, %(media)s, %(field)s, %(value)s, %(source)s,
                       %(person)s, %(verified)s, %(run)s)
               RETURNING id""",
            family_id=family_id,
            event=event_id,
            media=media_id,
            field=fact.field,
            value=fact.value,
            source=fact.source,
            person=uploader_id,
            verified=fact.verified,
            run=run_id,
        )
        ids.append(str(row["id"]))
    return ids


def _store_transcripts(
    conn: psycopg.Connection,
    family_id: str,
    audio_items: list[dict],
    scope: str,
    allow_external: bool,
    logger: logging.Logger,
    ctx: dict,
) -> Transcript | None:
    """Transcribe each voice note and store it with its voice features; returns the last one.

    A stub transcript (offline, nothing recorded) is stored under the model name "stub".
    """
    model = get_settings().transcribe_model
    transcript: Transcript | None = None
    for audio in audio_items:
        with log_step(logger, "transcribe", model=model, **ctx), local_path(audio["uri"]) as path:
            transcript, features = transcribe.run(path, scope, allow_external)
        db.execute(
            conn,
            """INSERT INTO transcripts (media_item_id, model, text, raw_json, duration_s,
                   speech_rate_wpm, pause_count, mean_pause_ms, max_pause_ms, avg_logprob,
                   low_confidence)
               SELECT %(media)s, %(model)s, %(text)s, %(raw)s, %(duration_s)s,
                   %(speech_rate_wpm)s, %(pause_count)s, %(mean_pause_ms)s, %(max_pause_ms)s,
                   %(avg_logprob)s, %(low_confidence)s
               FROM media_items WHERE id = %(media)s AND family_id = %(family_id)s
               ON CONFLICT (media_item_id) DO NOTHING""",
            family_id=family_id,
            media=audio["id"],
            model=models.STUB if transcript.raw.get("_mock") == models.STUB else model,
            text=transcript.text,
            raw=json.dumps(transcript.raw),
            **features,
        )
    return transcript


def _store_scene(
    conn: psycopg.Connection,
    item: dict,
    scope: str,
    allow_external: bool,
    logger: logging.Logger,
    ctx: dict,
) -> SceneDescription:
    """Describe the photo and store the (unverified) scene description.

    A stub scene (offline, nothing recorded) is stored under the model name "stub".
    """
    model = get_settings().vlm_model
    with log_step(logger, "describe", model=model, **ctx), local_path(item["uri"]) as path:
        scene = describe.run(path, scope, allow_external)
    db.execute(
        conn,
        """INSERT INTO scene_descriptions (media_item_id, model, setting, activities, objects,
               num_people, approx_era, mood, raw_json)
           SELECT %(media)s, %(model)s, %(setting)s, %(activities)s, %(objects)s,
               %(num_people)s, %(approx_era)s, %(mood)s, %(raw)s
           FROM media_items WHERE id = %(media)s AND family_id = %(family_id)s
           ON CONFLICT (media_item_id) DO NOTHING""",
        family_id=item["family_id"],
        media=item["id"],
        model=models.STUB if models.is_stub_scene(scene) else model,
        raw=json.dumps(scene.model_dump()),
        **scene.model_dump(),
    )
    return scene


def _resolve_people(
    conn: psycopg.Connection,
    item: dict,
    notes: FamilyNotes,
    facts: list[Fact],
    logger: logging.Logger,
) -> tuple[str | None, list[str], list[Fact]]:
    """Resolve the uploader and every person fact to family members.

    Returns (uploader id, person ids, facts). Person facts are rewritten to the person's
    canonical name; kinship-only mentions and repeats of the same person are dropped.
    """
    family_id, item_id = item["family_id"], str(item["id"])
    mentions = [notes.uploader_name] + [f.value for f in facts if f.field == "person"]
    resolved = resolve_mentions(conn, family_id, mentions, logger, item_id)
    uploader_id = resolved.get(notes.uploader_name) or (
        str(item["uploader_person_id"]) if item["uploader_person_id"] else None
    )
    names = {p.id: p.canonical_name for p in _family_people(conn, family_id)}
    person_ids, kept = [], []
    for fact in facts:
        if fact.field != "person":
            kept.append(fact)
            continue
        pid = resolved.get(fact.value)
        if pid is None or pid in person_ids:
            continue
        person_ids.append(pid)
        kept.append(fact.model_copy(update={"value": names[pid]}))
    if uploader_id:
        db.execute(
            conn,
            """UPDATE media_items SET uploader_person_id = %(person)s
               WHERE family_id = %(family_id)s AND (id = %(id)s OR parent_media_id = %(id)s)""",
            family_id=family_id,
            person=uploader_id,
            id=item_id,
        )
    return uploader_id, person_ids, kept


def _merge_into_event(
    conn: psycopg.Connection,
    family_id: str,
    match: link.EventCandidate,
    facts: list[Fact],
    item_id: str,
    uploader_id: str | None,
    run_id: str | None,
    logger: logging.Logger,
    ctx: dict,
) -> None:
    """Add a new upload's facts to an existing event and put disagreeing facts in a group.

    Unverified (model) facts the event already has, e.g. from the same scene, are not repeated.
    """
    event_id = match.event_id
    stored = db.fetch_all(
        conn,
        """SELECT field, value FROM facts
           WHERE family_id = %(family_id)s AND event_id = %(id)s AND retired_at IS NULL""",
        family_id=family_id,
        id=event_id,
    )
    facts = [
        f
        for f in facts
        if f.verified or not any(extract.same_fact(f, e["field"], e["value"]) for e in stored)
    ]
    existing = [
        link.ExistingFact(
            str(r["id"]),
            r["field"],
            r["value"],
            str(r["conflict_group"]) if r["conflict_group"] else None,
        )
        for r in db.fetch_all(
            conn,
            """SELECT id, field, value, conflict_group FROM facts
               WHERE family_id = %(family_id)s AND event_id = %(id)s AND verified
                 AND retired_at IS NULL""",
            family_id=family_id,
            id=event_id,
        )
    ]
    conflicts = link.find_conflicts(facts, existing)
    conflict_idx = {i for i, _ in conflicts}
    # Drop new verified facts that only repeat an existing verified fact.
    keep_idx = [
        i
        for i, f in enumerate(facts)
        if i in conflict_idx
        or not (f.verified and any(extract.same_fact(f, e.field, e.value) for e in existing))
    ]
    new_ids = _insert_facts(
        conn, family_id, event_id, item_id, uploader_id, [facts[i] for i in keep_idx], run_id
    )
    id_of = dict(zip(keep_idx, new_ids, strict=True))
    # One group per new fact: a fact that disagrees with several existing facts joins them
    # all, and any groups those facts were already in are merged into it (no one-member group).
    # group_of tracks each old fact's current group, so a later new fact sees earlier merges.
    group_of = {e.id: e.conflict_group for e in existing}
    for i in sorted({i for i, _ in conflicts}):
        olds = [old for j, old in conflicts if j == i]
        old_groups = sorted({group_of[o.id] for o in olds if group_of[o.id]})
        group = old_groups[0] if old_groups else str(uuid.uuid4())
        db.execute(
            conn,
            """UPDATE facts SET conflict_group = %(group)s
               WHERE family_id = %(family_id)s
                 AND (id = ANY(%(ids)s::uuid[]) OR conflict_group = ANY(%(groups)s::uuid[]))""",
            family_id=family_id,
            group=group,
            ids=[o.id for o in olds] + [id_of[i]],
            groups=old_groups,
        )
        for e in existing:
            if e in olds or group_of[e.id] in old_groups:
                group_of[e.id] = group
        log(
            logger,
            f"conflict on {olds[0].field}: facts {[o.id for o in olds]} vs new fact "
            f"{id_of[i]} (group {group})",
            logging.WARNING,
            step="conflict",
            **ctx,
        )
    db.execute(
        conn,
        """UPDATE memory_events SET updated_at = now()
           WHERE family_id = %(family_id)s AND id = %(id)s""",
        family_id=family_id,
        id=event_id,
    )
    log(
        logger,
        f"linked to existing event {event_id} (similarity {match.similarity:.3f})",
        step="link",
        **ctx,
    )


def _attach(
    conn: psycopg.Connection,
    family_id: str,
    event_id: str,
    person_ids: list[str],
    media_ids: list[str],
) -> None:
    """Link people and media items to the event (only rows of the same family)."""
    for pid in person_ids:
        db.execute(
            conn,
            """INSERT INTO event_people (event_id, person_id)
               SELECT %(event)s, id FROM people
               WHERE family_id = %(family_id)s AND id = %(person)s
               ON CONFLICT DO NOTHING""",
            family_id=family_id,
            event=event_id,
            person=pid,
        )
    for mid in media_ids:
        db.execute(
            conn,
            """INSERT INTO event_media (event_id, media_item_id)
               SELECT %(event)s, id FROM media_items
               WHERE family_id = %(family_id)s AND id = %(media)s
               ON CONFLICT DO NOTHING""",
            family_id=family_id,
            event=event_id,
            media=mid,
        )


def _store_phash(conn: psycopg.Connection, item: dict) -> str:
    """Compute the photo's perceptual hash and store it on the media item."""
    with local_path(item["uri"]) as path:
        value = photo_hash.phash(path)
    db.execute(
        conn,
        "UPDATE media_items SET phash = %(phash)s WHERE family_id = %(family_id)s AND id = %(id)s",
        family_id=item["family_id"],
        phash=value,
        id=item["id"],
    )
    return value


def _photo_matches(
    conn: psycopg.Connection, family_id: str, item_id: str, phash: str
) -> list[link.PhotoMatch]:
    """Existing events in this family that already have (nearly) the same photo."""
    rows = db.fetch_all(
        conn,
        """SELECT em.event_id, m.phash, e.approx_date
           FROM media_items m
           JOIN event_media em ON em.media_item_id = m.id
           JOIN memory_events e ON e.id = em.event_id
           WHERE m.family_id = %(family_id)s AND m.kind = 'photo'
             AND m.phash IS NOT NULL AND m.id <> %(id)s""",
        family_id=family_id,
        id=item_id,
    )
    limit = get_settings().phash_max_distance
    best: dict[str, link.PhotoMatch] = {}
    for r in rows:
        d = photo_hash.distance(phash, r["phash"])
        event_id = str(r["event_id"])
        if d <= limit and (event_id not in best or d < best[event_id].distance):
            best[event_id] = link.PhotoMatch(event_id, d, r["approx_date"])
    return list(best.values())


def _log_candidate(
    conn: psycopg.Connection,
    family_id: str,
    event_x: str,
    event_y: str,
    similarity: float,
    signals: dict,
) -> None:
    """Record a possible duplicate pair; a pair already decided by the family is left alone."""
    a, b = sorted([event_x, event_y])
    db.execute(
        conn,
        """INSERT INTO duplicate_candidates (family_id, event_a, event_b, similarity, signals)
           SELECT %(family_id)s, ea.id, eb.id, %(sim)s, %(signals)s::jsonb
           FROM memory_events ea, memory_events eb
           WHERE ea.id = %(a)s AND eb.id = %(b)s
             AND ea.family_id = %(family_id)s AND eb.family_id = %(family_id)s
           ON CONFLICT (family_id, event_a, event_b) DO UPDATE
               SET similarity = EXCLUDED.similarity, signals = EXCLUDED.signals,
                   updated_at = now()
               WHERE duplicate_candidates.status = 'pending'""",
        family_id=family_id,
        a=a,
        b=b,
        sim=similarity,
        signals=json.dumps(signals),
    )


def _check_media(
    conn: psycopg.Connection,
    family_id: str,
    photo_id: str,
    scene: SceneDescription,
    transcript: Transcript,
    notes: FamilyNotes,
    logger: logging.Logger,
    ctx: dict,
) -> None:
    """Flag this photo and any photo of the same family it looks swapped with.

    Called under the family lock, so every other photo of the family that is already
    processed is visible; each pair is therefore tested when the later of its two photos is
    processed. A photo's own match score (cosine of scene and voice) is stored with its flag.
    """
    with log_step(logger, "media_check", **ctx) as info:
        own = media_check.pair_vectors(
            describe.scene_text(scene), media_check.spoken_text(transcript.text, notes.notes)
        )
        # Other processed photos of this family with a voice note: their scene, latest
        # transcript and notes (the same inputs process_upload uses for its own photo).
        rows = db.fetch_all(
            conn,
            """SELECT DISTINCT ON (m.id) m.id::text AS id, s.raw_json AS scene,
                   t.text AS transcript, m.family_notes->>'notes' AS notes
               FROM media_items m
               JOIN scene_descriptions s ON s.media_item_id = m.id
               JOIN media_items a ON a.parent_media_id = m.id AND a.family_id = m.family_id
               JOIN transcripts t ON t.media_item_id = a.id
               WHERE m.family_id = %(family_id)s AND m.kind = 'photo' AND m.id <> %(id)s
               ORDER BY m.id, a.created_at DESC""",
            family_id=family_id,
            id=photo_id,
        )
        others = {
            r["id"]: media_check.pair_vectors(
                describe.scene_text(SceneDescription.model_validate(r["scene"])),
                media_check.spoken_text(r["transcript"], r["notes"]),
            )
            for r in rows
        }
        swapped = media_check.suspected_swaps(own, others, get_settings().media_mismatch_margin)
        info["compared"] = len(others)
        if not swapped:
            return
        info["flagged"] = len(swapped) + 1
        scores = {pid: media_check.cosine(*others[pid]) for pid in swapped}
        scores[photo_id] = media_check.cosine(*own)
        for pid, score in scores.items():
            db.execute(
                conn,
                """INSERT INTO media_flags (family_id, media_item_id, kind, score)
                   SELECT %(family_id)s, id, 'media_mismatch', %(score)s FROM media_items
                   WHERE family_id = %(family_id)s AND id = %(id)s
                   ON CONFLICT (media_item_id, kind) DO NOTHING""",
                family_id=family_id,
                id=pid,
                score=score,
            )


def process_upload(conn: psycopg.Connection, item: dict, logger: logging.Logger) -> str:
    """Run every step for one upload and write the results. Returns the event id."""
    settings = get_settings()
    family_id, item_id = item["family_id"], str(item["id"])
    run_id = str(item["pipeline_run_id"]) if item["pipeline_run_id"] else None
    # Seed data uses the git cache, generated data its own DVC cache, everything else
    # (real data and app uploads) the private real cache.
    scope = item["source"] if item["source"] in ("synthetic", "generated") else "real"
    notes = FamilyNotes.model_validate(item["family_notes"])
    # Both the family and this upload's contributor must allow external model APIs.
    allow_external = _allows_external_models(conn, family_id) and (
        notes.consent_external_models is not False
    )
    children = db.fetch_all(
        conn,
        """SELECT * FROM media_items WHERE family_id = %(family_id)s
           AND parent_media_id = %(id)s ORDER BY created_at""",
        family_id=family_id,
        id=item_id,
    )
    audio_items = (
        [item] if item["kind"] == "audio" else [c for c in children if c["kind"] == "audio"]
    )
    ctx = {"run_id": run_id, "item_id": item_id}
    if not settings.mock_models and not allow_external:
        log(
            logger,
            "no consent to external models (family or upload): using recorded or stub "
            "outputs instead of API calls",
            step="consent",
            **ctx,
        )

    transcript = _store_transcripts(
        conn, family_id, audio_items, scope, allow_external, logger, ctx
    )
    scene = (
        _store_scene(conn, item, scope, allow_external, logger, ctx)
        if item["kind"] == "photo"
        else None
    )
    with log_step(logger, "extract", model=settings.extraction_model, **ctx):
        extracted = extract.run(notes, transcript, scene, scope, allow_external)
        facts = extract.assign_provenance(extracted, notes, transcript, scene)

    db.lock_family(conn, family_id)
    if scene and transcript:
        _check_media(conn, family_id, item_id, scene, transcript, notes, logger, ctx)
    with log_step(logger, "resolve", **ctx):
        uploader_id, person_ids, facts = _resolve_people(conn, item, notes, facts, logger)

    # Verified family values win over the LLM's for the event's own date and place.
    verified_date = next((f.value for f in facts if f.field == "date" and f.verified), None)
    approx_date = verified_date or (extracted.approx_date.value if extracted.approx_date else None)
    place = next((f.value for f in facts if f.field == "place" and f.verified), None) or (
        extracted.place.value if extracted.place else None
    )
    # Fixed reference date, the same one training uses (train/serve parity).
    period = life_period(approx_date, _focal_birth_year(conn, family_id), REF_DATE)
    draft = chunk.build_chunk_text(
        chunk.ChunkInput(
            title=extracted.title,
            summary=extracted.summary,
            place=place,
            life_period=period,
            people=[f.value for f in facts if f.field == "person"],
            facts=[chunk.ChunkFact(f.field, f.value, f.verified) for f in facts],
            scenes=[describe.scene_text(scene)] if scene else [],
        )
    )
    with log_step(logger, "link", model=settings.embedding_model, **ctx) as step_info:
        [draft_vec] = embed([draft])
        photo_matches = (
            _photo_matches(conn, family_id, item_id, _store_phash(conn, item))
            if item["kind"] == "photo"
            else []
        )
        candidates = _candidates(
            conn, family_id, draft_vec, include=[m.event_id for m in photo_matches]
        )
        match = link.choose_event(
            candidates, set(person_ids), approx_date, settings.event_match_threshold
        )
        linked_by = "similarity" if match else None
        same_photo = link.photo_link(photo_matches, approx_date)
        if match is None and same_photo is not None:
            match = next(c for c in candidates if c.event_id == same_photo.event_id)
            linked_by = "same_photo"
        step_info["best_similarity"] = round(candidates[0].similarity, 4) if candidates else None
        step_info["linked"] = linked_by
        step_info["photo_matches"] = len(photo_matches)

    if match:
        event_id = match.event_id
        _merge_into_event(conn, family_id, match, facts, item_id, uploader_id, run_id, logger, ctx)
    else:
        row = db.execute(
            conn,
            """INSERT INTO memory_events (family_id, title, summary, approx_date, date_precision,
                   place, life_period, emotional_weight, pipeline_run_id)
               VALUES (%(family_id)s, %(title)s, %(summary)s, %(date)s, %(precision)s, %(place)s,
                   %(period)s, %(weight)s, %(run)s)
               RETURNING id""",
            family_id=family_id,
            title=extracted.title,
            summary=extracted.summary,
            date=approx_date,
            precision=date_precision(approx_date),
            place=place,
            period=period,
            weight=notes.emotional_weight or extracted.emotional_weight,
            run=run_id,
        )
        event_id = str(row["id"])
        _insert_facts(conn, family_id, event_id, item_id, uploader_id, facts, run_id)

    for other, similarity, signals in link.borderline(
        candidates,
        photo_matches,
        event_id,
        set(person_ids),
        approx_date,
        settings.duplicate_candidate_min,
    ):
        _log_candidate(conn, family_id, event_id, other, similarity, signals)

    media_ids = [item_id] + [str(c["id"]) for c in children]
    _attach(conn, family_id, event_id, person_ids, media_ids)
    with log_step(logger, "chunk", **ctx):
        rebuild_chunk(conn, family_id, event_id, run_id, logger, item_id)
    _set_status(conn, family_id, media_ids, "done")
    return event_id


def add_voice_note(conn: psycopg.Connection, photo: dict, voice: dict, logger) -> str:
    """Fold a voice note added after its photo was processed into the photo's event.

    The same steps as process_upload, for the new audio only: transcribe it, extract with the
    voice note's own family notes and the photo's stored scene, resolve people, merge the facts
    into the photo's event (disagreements are flagged, never resolved), attach, rebuild the
    chunk. Returns the event id.
    """
    family_id, item_id = photo["family_id"], str(voice["id"])
    run_id = str(voice["pipeline_run_id"]) if voice["pipeline_run_id"] else None
    scope = voice["source"] if voice["source"] in ("synthetic", "generated") else "real"
    notes = FamilyNotes.model_validate(voice["family_notes"])
    # Same rule as process_upload: family consent AND this upload's own choice. The photo's
    # scene goes into extraction too, so the photo uploader's choice counts as well.
    photo_notes = FamilyNotes.model_validate(photo["family_notes"])
    allow_external = (
        _allows_external_models(conn, family_id)
        and notes.consent_external_models is not False
        and photo_notes.consent_external_models is not False
    )
    ctx = {"run_id": run_id, "item_id": item_id}
    event_id = db.fetch_one(
        conn,
        """SELECT em.event_id::text AS id FROM event_media em
           JOIN media_items m ON m.id = em.media_item_id
           WHERE m.family_id = %(family_id)s AND m.id = %(id)s""",
        family_id=family_id,
        id=photo["id"],
    )["id"]
    transcript = _store_transcripts(conn, family_id, [voice], scope, allow_external, logger, ctx)
    scene_row = db.fetch_one(
        conn,
        """SELECT s.raw_json FROM scene_descriptions s JOIN media_items m ON m.id = s.media_item_id
           WHERE m.family_id = %(family_id)s AND m.id = %(id)s""",
        family_id=family_id,
        id=photo["id"],
    )
    scene = SceneDescription.model_validate(scene_row["raw_json"]) if scene_row else None
    model = get_settings().extraction_model
    with log_step(logger, "extract", model=model, **ctx):
        extracted = extract.run(notes, transcript, scene, scope, allow_external)
        facts = extract.assign_provenance(extracted, notes, transcript, scene)

    db.lock_family(conn, family_id)
    # The photo's own notes, as process_upload used and _check_media reads for stored photos.
    if scene and transcript:
        _check_media(conn, family_id, str(photo["id"]), scene, transcript, photo_notes, logger, ctx)
    with log_step(logger, "resolve", **ctx):
        uploader_id, person_ids, facts = _resolve_people(conn, voice, notes, facts, logger)
    match = link.EventCandidate(event_id, 1.0, None, frozenset())
    _merge_into_event(conn, family_id, match, facts, item_id, uploader_id, run_id, logger, ctx)
    _attach(conn, family_id, event_id, person_ids, [item_id])
    with log_step(logger, "chunk", **ctx):
        rebuild_chunk(conn, family_id, event_id, run_id, logger, item_id)
    _set_status(conn, family_id, [item_id], "done")
    return event_id


def process_item(pool, item_id: str, logger: logging.Logger) -> str:
    """Process one media item by id (a child voice note is processed via its photo).

    A voice note added after its photo was processed is folded into the photo's event on its
    own (add_voice_note). An item that is already done, or `processing` within its lease (another
    instance has it), is skipped, so the work is never repeated. Returns the final status:
    'done' or 'failed', or 'processing' for an item skipped because it is leased elsewhere.
    """
    with pool.connection() as conn:
        # FOR UPDATE: a second instance claiming the same item waits here until this one has
        # committed `processing`, then sees the lease and skips it.
        item = db.fetch_one_global(
            conn,
            """SELECT *, updated_at >= now() - %(lease)s * interval '1 minute' AS leased
               FROM media_items WHERE id = %(id)s FOR UPDATE""",
            id=item_id,
            lease=get_settings().processing_lease_minutes,
        )
        if item is None:
            raise KeyError(item_id)
        if item["status"] == "done" or (item["status"] == "processing" and item["leased"]):
            return item["status"]
        root = item
        if item["parent_media_id"]:
            root = db.fetch_one_global(
                conn,
                """SELECT *, updated_at >= now() - %(lease)s * interval '1 minute' AS leased
                   FROM media_items WHERE id = %(id)s""",
                id=item["parent_media_id"],
                lease=get_settings().processing_lease_minutes,
            )
            if root["status"] == "processing" and root["leased"]:
                return "processing"  # another instance is processing the photo with this child
        late = root["status"] == "done"  # only the new voice note is left to do
        family_id, root_id = root["family_id"], str(root["id"])
        children = db.fetch_all(
            conn,
            """SELECT id FROM media_items WHERE family_id = %(family_id)s
                 AND parent_media_id = %(id)s""",
            family_id=family_id,
            id=root_id,
        )
        ids = [str(item["id"])] if late else [root_id] + [str(r["id"]) for r in children]
        _set_status(conn, family_id, ids, "processing")
        conn.commit()
        try:
            with (
                conn.transaction(),
                log_step(
                    logger,
                    "process_upload",
                    item_id=ids[0],
                    run_id=str(root["pipeline_run_id"]) if root["pipeline_run_id"] else None,
                ),
            ):
                if late:
                    add_voice_note(conn, root, item, logger)
                else:
                    process_upload(conn, root, logger)
            return "done"
        except Exception as exc:  # one bad item must never stop the batch
            _set_status(conn, family_id, ids, "failed", f"{type(exc).__name__}: {exc}")
            conn.commit()
            return "failed"


def pending_uploads(pool) -> list[str]:
    """Ids of every pending upload root, plus pending voice notes whose photo is already done
    (added later), oldest first (the startup batch's work queue)."""
    with pool.connection() as conn:
        # Items left `processing` by a crash or restart are retried once their lease is over;
        # younger ones may belong to another running instance.
        db.execute_global(
            conn,
            """UPDATE media_items SET status = 'pending', updated_at = now()
               WHERE status = 'processing'
                 AND updated_at < now() - %(lease)s * interval '1 minute'""",
            lease=get_settings().processing_lease_minutes,
        )
        rows = db.fetch_all_global(
            conn,
            """SELECT m.id FROM media_items m LEFT JOIN media_items p ON p.id = m.parent_media_id
               WHERE m.status = 'pending' AND (m.parent_media_id IS NULL OR p.status = 'done')
               ORDER BY m.created_at, m.id""",
        )
    return [str(r["id"]) for r in rows]


def record_batch(pool, counts: dict) -> None:
    """Add the processor's counts to the latest pipeline run (shown in the UI footer)."""
    with pool.connection() as conn:
        db.execute_global(
            conn,
            """UPDATE pipeline_runs SET counts = counts || %(counts)s::jsonb
               WHERE id = (SELECT id FROM pipeline_runs ORDER BY started_at DESC LIMIT 1)""",
            counts=json.dumps(counts),
        )
