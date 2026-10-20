"""Real manifests: consent is enforced and an empty folder is skipped."""

import logging

from loaders import load_real

MANIFEST = """
family_id: team-x
focal_person: {name: Sam, birth_year: 2003}
people:
  - {name: Lee, relationship: friend}
items:
  - media_file: media/a.jpg
    uploader_name: Lee
    uploader_relationship: friend
    notes: "Sam's first concert."
    consent: true
  - media_file: media/b.jpg
    uploader_name: Pat
    uploader_relationship: cousin
    notes: "No consent recorded."
  - media_file: media/c.jpg
    uploader_name: Pat
    uploader_relationship: cousin
    notes: "Explicitly declined."
    consent: false
"""


def test_items_without_consent_are_rejected(tmp_path):
    (tmp_path / "team-x").mkdir()
    (tmp_path / "team-x" / "manifest.yaml").write_text(MANIFEST)
    [family] = load_real(tmp_path, logging.getLogger("t"))
    assert len(family.uploads) == 1
    assert family.rejected_no_consent == 2
    assert family.uploads[0].notes.notes == "Sam's first concert."
    assert {p.name for p in family.people} == {"Sam", "Lee"}


def test_missing_real_folder_is_skipped(tmp_path):
    assert load_real(tmp_path / "nope", logging.getLogger("t")) == []
