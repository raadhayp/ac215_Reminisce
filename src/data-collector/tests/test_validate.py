"""The committed seed families pass the shared validator (rules tested in reminisce_common)."""

from loaders import load_synthetic
from reminisce_common.validation import validate_all


def test_committed_synthetic_data_is_valid(settings):
    families = load_synthetic(settings.synthetic_dir)
    assert len(families) == 3
    assert sum(len(f.uploads) for f in families) == 25  # 24 memories, one uploaded twice
    validate_all(families)
