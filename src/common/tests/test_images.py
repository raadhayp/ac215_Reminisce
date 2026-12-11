"""Only JPEG, PNG and WebP decoders ever run on family photos."""

import io

import pytest
from PIL import Image

from reminisce_common.images import NotAPhoto, open_photo


def image_bytes(fmt: str) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(out, fmt)
    return out.getvalue()


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_allowed_formats_open(fmt, tmp_path):
    with open_photo(image_bytes(fmt)) as image:
        assert image.format == fmt
    path = tmp_path / f"x.{fmt.lower()}"
    path.write_bytes(image_bytes(fmt))
    assert open_photo(path).size == (8, 8)


@pytest.mark.parametrize("fmt", ["GIF", "BMP", "TIFF"])
def test_other_formats_are_refused(fmt):
    with pytest.raises(NotAPhoto):
        open_photo(image_bytes(fmt))


def test_junk_is_refused():
    with pytest.raises(NotAPhoto):
        open_photo(b"\xff\xd8 not a jpeg")


def test_clean_photo_drops_exif_and_is_deterministic():
    from reminisce_common.images import clean_photo

    image = Image.new("RGB", (3000, 1000), "blue")
    exif = image.getexif()
    exif[0x010F] = "PhoneMaker"
    raw = io.BytesIO()
    image.save(raw, "JPEG", exif=exif)
    cleaned = clean_photo(raw.getvalue())
    assert cleaned == clean_photo(raw.getvalue())  # same input, same bytes: dedup holds
    assert b"PhoneMaker" not in cleaned
    with Image.open(io.BytesIO(cleaned)) as out:
        assert out.format == "JPEG" and not out.getexif() and out.size == (1600, 533)


def test_huge_canvas_is_refused_before_decoding(monkeypatch):
    """A small file that declares too many pixels is refused from its header (no decode)."""
    from reminisce_common import images

    monkeypatch.setattr(images, "MAX_PIXELS", 63)  # an 8 x 8 image has 64
    with pytest.raises(NotAPhoto, match="too large"):
        open_photo(image_bytes("PNG"))
