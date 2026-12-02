"""Write validated families into Postgres: families, people, and pending media items.

Everything is idempotent, so running the collector twice registers nothing new:
- families and people are upserted by (id) and (family_id, canonical_name);
- media items are unique on (family_id, sha256, uploader): the same file registered again by
  the same uploader is the same item, while the same file from another family member is a new
  item with that person's own notes. An existing item keeps its status, except `failed`
  items, which are reset to `pending` so the processor retries them.
"""

import json
from pathlib import Path

import psycopg

from reminisce_common import db
from reminisce_common.family_data import CollectedFamily, CollectedPerson
from reminisce_common.storage import path_to_uri, sha256_bytes
from reminisce_common.validation import resolve_person


def upsert_family(conn: psycopg.Connection, family: CollectedFamily) -> None:
    """Insert or update the family row, including its external-model consent.

    The consent always follows the latest data: withdrawing it in a manifest takes effect on
    the next run.
    """
    db.execute_global(
        conn,
        """INSERT INTO families (id, name, allow_external_models)
           VALUES (%(id)s, %(name)s, %(allow)s)
           ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name,
               allow_external_models = EXCLUDED.allow_external_models""",
        id=family.family_id,
        name=family.name,
        allow=family.allow_external_models,
    )


def upsert_person(conn: psycopg.Connection, family_id: str, person: CollectedPerson) -> str:
    """Insert or update a family-supplied person; returns the person id."""
    row = db.execute(
        conn,
        """INSERT INTO people (family_id, canonical_name, aliases, relationship_to_focal,
                               birth_year, is_focal, needs_confirmation)
           VALUES (%(family_id)s, %(name)s, %(aliases)s, %(rel)s, %(birth)s, %(focal)s, false)
           ON CONFLICT (family_id, canonical_name) DO UPDATE SET
               aliases = ARRAY(SELECT DISTINCT unnest(people.aliases || EXCLUDED.aliases)),
               relationship_to_focal = EXCLUDED.relationship_to_focal,
               birth_year = COALESCE(EXCLUDED.birth_year, people.birth_year),
               is_focal = EXCLUDED.is_focal,
               needs_confirmation = false
           RETURNING id""",
        family_id=family_id,
        name=person.name,
        aliases=person.aliases,
        rel=person.relationship,
        birth=person.birth_year,
        focal=person.is_focal,
    )
    return str(row["id"])


def register_media(
    conn: psycopg.Connection,
    *,
    family_id: str,
    kind: str,
    path: Path,
    uploader_id: str | None,
    notes: dict,
    source: str,
    run_id: str,
    parent_id: str | None = None,
) -> tuple[str, bool]:
    """Register one file as a pending media item. Returns (id, newly_created)."""
    digest = sha256_bytes(path.read_bytes())
    row = db.execute(
        conn,
        """INSERT INTO media_items (family_id, kind, uri, sha256, uploader_person_id,
                                    parent_media_id, family_notes, source, status, pipeline_run_id)
           VALUES (%(family_id)s, %(kind)s, %(uri)s, %(sha)s, %(uploader)s, %(parent)s,
                   %(notes)s, %(source)s, 'pending', %(run)s)
           ON CONFLICT (family_id, sha256, uploader_key) DO NOTHING
           RETURNING id""",
        family_id=family_id,
        kind=kind,
        uri=path_to_uri(path),
        sha=digest,
        uploader=uploader_id,
        parent=parent_id,
        notes=json.dumps(notes),
        source=source,
        run=run_id,
    )
    if row:
        return str(row["id"]), True
    existing = db.execute(
        conn,
        """UPDATE media_items
           SET status = CASE WHEN status = 'failed' THEN 'pending' ELSE status END,
               error = CASE WHEN status = 'failed' THEN NULL ELSE error END,
               updated_at = now()
           WHERE family_id = %(family_id)s AND sha256 = %(sha)s
             AND uploader_key IS NOT DISTINCT FROM uploader_key(%(uploader)s)
           RETURNING id""",
        family_id=family_id,
        sha=digest,
        uploader=notes.get("uploader_name"),
    )
    return str(existing["id"]), False


def register_family(conn: psycopg.Connection, family: CollectedFamily, run_id: str) -> dict:
    """Register one family and all its uploads; returns counts for pipeline_runs."""
    upsert_family(conn, family)
    person_ids = {p.name: upsert_person(conn, family.family_id, p) for p in family.people}
    counts = {"photos": 0, "audio": 0, "new_items": 0}
    for upload in family.uploads:
        notes = upload.notes
        # The resolver validation used; validation already rejected ambiguous names, this
        # guards callers that skip it. Unmatched (real data only): the processor decides.
        uploader, rule = resolve_person(family, notes.uploader_name)
        if rule == "ambiguous":
            raise ValueError(
                f"{family.family_id}: uploader {notes.uploader_name!r} matches more than one "
                "person; use their full name"
            )
        uploader_id = person_ids[uploader.name] if uploader else None
        notes_json = notes.model_dump(mode="json")
        photo_id, new = register_media(
            conn,
            family_id=family.family_id,
            kind="photo",
            path=upload.photo_path,
            uploader_id=uploader_id,
            notes=notes_json,
            source=family.source,
            run_id=run_id,
        )
        counts["photos"] += 1
        counts["new_items"] += int(new)
        if upload.audio_path:
            _, new = register_media(
                conn,
                family_id=family.family_id,
                kind="audio",
                path=upload.audio_path,
                uploader_id=uploader_id,
                notes=notes_json,
                source=family.source,
                run_id=run_id,
                parent_id=photo_id,
            )
            counts["audio"] += 1
            counts["new_items"] += int(new)
    return counts
