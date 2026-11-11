"""Collector fixtures: test env defaults and small family builders."""

import tempfile
from pathlib import Path

import pytest

from reminisce_common.testing import apply_test_env


def pytest_configure(config):
    """Apply test defaults before any module reads settings."""
    apply_test_env(Path(tempfile.mkdtemp(prefix="reminisce-collector-")))


@pytest.fixture
def settings():
    from reminisce_common.config import Settings

    return Settings()


@pytest.fixture
def make_family(tmp_path):
    """Build a small valid CollectedFamily; tweak fields per test."""
    from models import CollectedFamily, CollectedPerson, CollectedUpload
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


@pytest.fixture
def generated_dataset(settings):
    """Copy the seed family fam-marsh into GENERATED_DIR as dataset `t`, family `gen-t-001`.

    Stands in for synthetic-generator output: same family.json schema, a gen- family id.
    """
    import json
    import shutil

    seed = settings.synthetic_dir / "families" / "fam-marsh"
    dest = settings.generated_dir / "t" / "families" / "gen-t-001"
    shutil.rmtree(settings.generated_dir, ignore_errors=True)
    shutil.copytree(seed, dest)
    family = json.loads((dest / "family.json").read_text())
    family["family_id"] = "gen-t-001"
    (dest / "family.json").write_text(json.dumps(family))
    yield settings.generated_dir
    shutil.rmtree(settings.generated_dir, ignore_errors=True)
