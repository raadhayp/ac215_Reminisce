"""Registration keys: the same file from two relatives is two accounts, not one."""

import pytest

from reminisce_common import db
from reminisce_common.family_data import CollectedFamily, CollectedPerson, CollectedUpload
from reminisce_common.schemas import FamilyNotes
from reminisce_common.testing import require_database, reset_test_database


def family(photo, uploads, extra_people=()):
    """A family whose uploads all use the same photo file."""
    return CollectedFamily(
        family_id="fam-t",
        name="T",
        source="synthetic",
        allow_external_models=True,
        people=[
            CollectedPerson(name="May Lee", relationship="self", birth_year=1950, is_focal=True),
            CollectedPerson(name="Ann Lee", relationship="daughter", birth_year=1975),
            CollectedPerson(name="Bo Lee", relationship="son", birth_year=1978),
            *extra_people,
        ],
        uploads=[
            CollectedUpload(
                photo_path=photo,
                audio_path=None,
                notes=FamilyNotes(uploader_name=who, notes=text, approx_date="1990"),
            )
            for who, text in uploads
        ],
    )


@pytest.mark.integration
def test_same_photo_from_two_relatives_keeps_both_accounts(settings, tmp_path):
    require_database(settings)
    reset_test_database(settings)
    from register import register_family

    photo = tmp_path / "p.jpg"
    photo.write_bytes(b"one photo")
    accounts = [("Ann Lee", "Mom at the lake with Ann."), ("Bo Lee", "Bo remembers the lake.")]
    with db.connect(settings) as conn:
        run = db.execute_global(
            conn,
            "INSERT INTO pipeline_runs (data_version, git_commit) VALUES ('t', 't') RETURNING id",
        )
        counts = register_family(conn, family(photo, accounts), str(run["id"]))
        again = register_family(conn, family(photo, accounts), str(run["id"]))  # idempotent
        items = db.fetch_all_global(
            conn, "SELECT family_notes FROM media_items ORDER BY created_at"
        )
    assert counts["new_items"] == 2 and again["new_items"] == 0
    assert [i["family_notes"]["notes"] for i in items] == [text for _, text in accounts]


def _run(conn):
    row = db.execute_global(
        conn, "INSERT INTO pipeline_runs (data_version, git_commit) VALUES ('t', 't') RETURNING id"
    )
    return str(row["id"])


@pytest.mark.integration
def test_uploader_with_a_title_resolves_like_validation(settings, tmp_path):
    """'Aunt Ann' passes validation, so registration must find the same person."""
    require_database(settings)
    reset_test_database(settings)
    from register import register_family

    photo = tmp_path / "p.jpg"
    photo.write_bytes(b"one photo")
    with db.connect(settings) as conn:
        register_family(conn, family(photo, [("Aunt Ann", "At the lake.")]), _run(conn))
        [item] = db.fetch_all_global(
            conn,
            """SELECT p.canonical_name FROM media_items m
               JOIN people p ON p.id = m.uploader_person_id""",
        )
    assert item["canonical_name"] == "Ann Lee"


@pytest.mark.integration
def test_ambiguous_uploader_fails_clearly(settings, tmp_path):
    """Two people named Ann: a bare 'Ann' must not silently pick one of them."""
    require_database(settings)
    reset_test_database(settings)
    from register import register_family

    photo = tmp_path / "p.jpg"
    photo.write_bytes(b"one photo")
    cousin = CollectedPerson(name="Ann Kim", relationship="niece", birth_year=1980)
    with db.connect(settings) as conn, pytest.raises(ValueError, match="more than one"):
        register_family(conn, family(photo, [("Ann", "At the lake.")], [cousin]), _run(conn))
