"""Perceptual hashes match the same picture after re-saving, and not a different one."""

from PIL import Image

from reminisce_common.testing import repo_root
from steps.photo_hash import distance, phash

SEED = repo_root() / "data" / "synthetic" / "families"


def test_resized_resaved_copy_is_the_same_picture(tmp_path):
    original = SEED / "fam-marsh" / "media" / "h02_photo.jpg"
    copy = tmp_path / "copy.jpg"
    with Image.open(original) as image:
        image.resize((400, 400)).save(copy, "JPEG", quality=60)
    assert distance(phash(original), phash(copy)) <= 6


def test_different_photos_are_far_apart():
    a = phash(SEED / "fam-marsh" / "media" / "h02_photo.jpg")
    b = phash(SEED / "fam-okafor" / "media" / "o05a_photo.jpg")
    assert distance(a, b) > 6
