"""Common-package fixtures: test env defaults and (optionally) a fresh test database."""

import pytest

from reminisce_common.testing import apply_test_env


def pytest_configure(config):
    """Apply test defaults before any module reads settings."""
    import tempfile
    from pathlib import Path

    apply_test_env(Path(tempfile.mkdtemp(prefix="reminisce-common-")))


@pytest.fixture
def settings():
    """Fresh settings for each test (bypasses the per-process cache)."""
    from reminisce_common.config import Settings

    return Settings()


@pytest.fixture
def make_family(tmp_path):
    """Build a small valid CollectedFamily; tweak fields per test."""
    from reminisce_common.family_data import CollectedFamily, CollectedPerson, CollectedUpload
    from reminisce_common.schemas import FamilyNotes

    def build(**overrides):
        photo = tmp_path / "p.jpg"
        photo.write_bytes(b"jpeg")
        notes = FamilyNotes(
            uploader_name="Ann Lee",
            notes="Mom at the lake.",
            approx_date="1990-07",
            people_mentioned=["Mom", "Ann"],
        )
        family = CollectedFamily(
            family_id="fam-t",
            name="T",
            source="synthetic",
            allow_external_models=True,
            people=[
                CollectedPerson(
                    name="May Lee", relationship="self", birth_year=1950, is_focal=True
                ),
                CollectedPerson(name="Ann Lee", relationship="daughter", birth_year=1975),
            ],
            uploads=[CollectedUpload(photo_path=photo, audio_path=None, notes=notes)],
        )
        return family.model_copy(update=overrides)

    return build
