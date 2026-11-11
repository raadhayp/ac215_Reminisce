"""Registration keys: the same file from two relatives is two accounts, not one."""

import pytest

from reminisce_common import db
from reminisce_common.family_data import CollectedFamily, CollectedPerson, CollectedUpload
from reminisce_common.schemas import FamilyNotes
from reminisce_common.testing import require_database, reset_test_database


def family(photo, uploads):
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
