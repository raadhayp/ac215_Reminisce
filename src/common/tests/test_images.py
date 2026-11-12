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
