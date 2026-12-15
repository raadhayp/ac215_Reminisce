"""Read queries for the memory graph. Every one is scoped by family_id.

Facts are grouped for the UI into three buckets:
- verified:   family-supplied and not disputed
- unverified: from a transcript, the vision model, or LLM inference
- conflicts:  verified facts that disagree with each other, grouped by conflict_group
"""

from collections import defaultdict

import psycopg

from reminisce_common import db


def family_access(conn: psycopg.Connection, family_id: str, account_id: str | None) -> dict | None:
    """None if the family does not exist; else whether it is private and the caller a member.

    Privacy is stored on the family (families.is_private), not inferred from its members, so a
    private family can never become public by losing its last member.
    """
    return db.fetch_one(
        conn,
        """SELECT f.is_private AS private,
                  EXISTS (SELECT 1 FROM family_members m WHERE m.family_id = f.id
                          AND m.account_id = %(account_id)s) AS member
           FROM families f WHERE f.id = %(family_id)s""",
        family_id=family_id,
        account_id=account_id,
    )


def account_for_session(conn: psycopg.Connection, token_hash: str) -> dict | None:
    """The account behind an unexpired session (accounts are not family data)."""
    return db.fetch_one_global(
        conn,
        """SELECT a.id, a.email, a.display_name FROM login_sessions s
           JOIN accounts a ON a.id = s.account_id
           WHERE s.token_hash = %(h)s AND s.expires_at > now()""",
        h=token_hash,
    )


# Sample families the app shows first, in this order: three generated ones with natural-looking
# photos (Yoon, Doyle, Caldwell), then Okafor, the one with recorded answers and a review queue.
FEATURED_FAMILIES = ["gen-v2-023", "gen-v2-022", "gen-v2-024", "fam-okafor"]


def list_families(conn: psycopg.Connection, account_id: str | None = None) -> list[dict]:
    """The families this caller may see, with small counts (the family selector).

    Every demo family, plus the private families the account is a member of (`mine` true).
    The app opens on the first one: the caller's own family, else FEATURED_FAMILIES, then the
    other hand-made families. Other generated ones come last (most have placeholder photos).
    """
    return db.fetch_all_global(
        conn,
        """SELECT f.id, f.name,
                  (SELECT count(*) FROM memory_events e WHERE e.family_id = f.id) AS memories,
                  (SELECT count(*) FROM people p WHERE p.family_id = f.id) AS people,
                  (SELECT p.canonical_name FROM people p
                   WHERE p.family_id = f.id AND p.is_focal LIMIT 1) AS focal_person,
                  EXISTS (SELECT 1 FROM family_members m WHERE m.family_id = f.id
                          AND m.account_id = %(account_id)s) AS mine
           FROM families f
           WHERE NOT f.is_private
              OR EXISTS (SELECT 1 FROM family_members m WHERE m.family_id = f.id
                         AND m.account_id = %(account_id)s)
           ORDER BY mine DESC, array_position(%(featured)s::text[], f.id),
                    f.id LIKE 'gen-%%', f.name""",
        account_id=account_id,
        featured=FEATURED_FAMILIES,
    )


def list_people(conn: psycopg.Connection, family_id: str) -> list[dict]:
    """Everyone in one family, focal person first, unconfirmed people last."""
    rows = db.fetch_all(
        conn,
        """SELECT p.id, p.canonical_name, p.aliases, p.relationship_to_focal, p.birth_year,
                  p.is_focal, p.needs_confirmation,
                  (SELECT count(*) FROM event_people ep WHERE ep.person_id = p.id) AS memories
           FROM people p WHERE p.family_id = %(family_id)s
           ORDER BY p.is_focal DESC, p.needs_confirmation, p.canonical_name""",
        family_id=family_id,
    )
    return [{**r, "id": str(r["id"])} for r in rows]


def focal_name(conn: psycopg.Connection, family_id: str) -> str | None:
    """The family's focal person's name, or None."""
    row = db.fetch_one(
        conn,
        "SELECT canonical_name FROM people WHERE family_id = %(family_id)s AND is_focal",
        family_id=family_id,
    )
    return row["canonical_name"] if row else None


def _group_facts(facts: list[dict]) -> dict:
    """Split facts into verified, unverified and conflict groups for the UI."""
    verified, unverified, groups = [], [], defaultdict(list)
    for f in facts:
        fact = {
            "id": str(f["id"]),
            "field": f["field"],
            "value": f["value"],
            "source": f["source"],
            "verified": f["verified"],
            "source_person": f["source_person"],
        }
        if f["conflict_group"]:
            groups[str(f["conflict_group"])].append(fact)
        elif f["verified"]:
            verified.append(fact)
        else:
            unverified.append(fact)
    conflicts = [
        {"conflict_group": g, "field": items[0]["field"], "facts": items}
        for g, items in sorted(groups.items())
    ]
    return {"verified": verified, "unverified": unverified, "conflicts": conflicts}


def memories(conn: psycopg.Connection, family_id: str, event_id: str | None = None) -> list[dict]:
    """Events with people, media (incl. transcripts and scenes) and grouped facts."""
    events = db.fetch_all(
        conn,
        """SELECT e.* FROM memory_events e
           WHERE e.family_id = %(family_id)s
             AND (%(event_id)s::uuid IS NULL OR e.id = %(event_id)s::uuid)
           ORDER BY e.approx_date NULLS LAST, e.created_at""",
        family_id=family_id,
        event_id=event_id,
    )
    if not events:
        return []
    ids = [e["id"] for e in events]
    people = db.fetch_all(
        conn,
        """SELECT ep.event_id, p.id, p.canonical_name, p.aliases, p.needs_confirmation, p.is_focal
           FROM event_people ep JOIN people p ON p.id = ep.person_id
           WHERE p.family_id = %(family_id)s AND ep.event_id = ANY(%(ids)s)
           ORDER BY p.is_focal DESC, p.canonical_name""",
        family_id=family_id,
        ids=ids,
    )
    media = db.fetch_all(
        conn,
        """SELECT em.event_id, m.id, m.kind, m.status, m.source, m.created_at,
                  m.family_notes->>'uploader_name' AS uploader,
                  m.family_notes->>'notes' AS notes, m.family_notes->>'caption' AS caption,
                  t.text AS transcript, t.speech_rate_wpm, t.pause_count, t.mean_pause_ms,
                  t.max_pause_ms, t.low_confidence, t.model AS transcript_model,
                  s.setting, s.activities, s.objects, s.num_people, s.approx_era, s.mood,
                  s.model AS scene_model
           FROM event_media em JOIN media_items m ON m.id = em.media_item_id
           LEFT JOIN transcripts t ON t.media_item_id = m.id
           LEFT JOIN scene_descriptions s ON s.media_item_id = m.id
           WHERE m.family_id = %(family_id)s AND em.event_id = ANY(%(ids)s)
           ORDER BY m.created_at, m.kind DESC""",
        family_id=family_id,
        ids=ids,
    )
    facts = db.fetch_all(
        conn,
        """SELECT f.*, p.canonical_name AS source_person FROM facts f
           LEFT JOIN people p ON p.id = f.source_person_id
           WHERE f.family_id = %(family_id)s AND f.event_id = ANY(%(ids)s)
             AND f.retired_at IS NULL
           ORDER BY f.field, f.value""",
        family_id=family_id,
        ids=ids,
    )
    by_event: dict = defaultdict(lambda: {"people": [], "media": [], "facts": []})
    # Who a family member named in each memory; anyone else comes from a model or a voice note
    # (the same rule as the search chunk's People line).
    named = {(f["event_id"], f["value"]) for f in facts if f["field"] == "person" and f["verified"]}
    for p in people:
        by_event[p["event_id"]]["people"].append(
            {
                "id": str(p["id"]),
                "name": p["canonical_name"],
                "needs_confirmation": p["needs_confirmation"],
                "is_focal": p["is_focal"],
                "verified": any(
                    (p["event_id"], n) in named for n in [p["canonical_name"], *p["aliases"]]
                ),
            }
        )
    for m in media:
        item = {
            k: v
            for k, v in m.items()
            if k not in ("event_id", "id", "created_at") and v is not None
        }
        item["id"] = str(m["id"])
        item["url"] = f"/families/{family_id}/media/{m['id']}"
        by_event[m["event_id"]]["media"].append(item)
    for f in facts:
        by_event[f["event_id"]]["facts"].append(f)

    result = []
    for e in events:
        extra = by_event[e["id"]]
        result.append(
            {
                "id": str(e["id"]),
                "title": e["title"],
                "summary": e["summary"],
                "approx_date": e["approx_date"],
                "date_precision": e["date_precision"],
                "place": e["place"],
                "life_period": e["life_period"],
                "emotional_weight": e["emotional_weight"],
                "people": extra["people"],
                "media": extra["media"],
                "facts": _group_facts(extra["facts"]),
                "updated_at": e["updated_at"].isoformat(),
            }
        )
    return result


def media_item(conn: psycopg.Connection, family_id: str, media_id: str) -> dict | None:
    """One media item, only if it belongs to the family."""
    return db.fetch_one(
        conn,
        """SELECT m.*, (SELECT em.event_id FROM event_media em
                        WHERE em.media_item_id = m.id LIMIT 1) AS event_id
           FROM media_items m WHERE m.family_id = %(family_id)s AND m.id = %(id)s::uuid""",
        family_id=family_id,
        id=media_id,
    )


def latest_run(conn: psycopg.Connection) -> dict | None:
    return db.fetch_one_global(conn, "SELECT * FROM pipeline_runs ORDER BY started_at DESC LIMIT 1")
