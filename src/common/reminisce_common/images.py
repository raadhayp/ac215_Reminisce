"""Opening family photos safely.

Photos come from families, so they are untrusted input. Pillow can decode dozens of formats,
and most of its security advisories are in decoders we never need (TIFF, BMP, GIF, PDF, ...).
Every place that opens a photo (the API upload, the processor's pHash, the intake CLI) goes
through `open_photo`, which only lets Pillow try JPEG, PNG and WebP.

Photos also carry hidden metadata: camera, time and often GPS location. `clean_photo` keeps
only the pixels, so nothing a family did not choose to share is stored.
"""

import io
from pathlib import Path

from PIL import Image, ImageOps

ALLOWED_FORMATS = ("JPEG", "PNG", "WEBP")
MAX_EDGE = 1600  # longest side of a stored photo, in pixels
# Refused before decoding: a small, highly compressible file can declare a huge canvas (a 13000 x
# 13000 PNG of 0.5 MB decodes to ~1.3 GB). 40 MP covers every phone and camera photo.
MAX_PIXELS = 40_000_000


class NotAPhoto(ValueError):
    """The bytes are not a readable JPEG, PNG or WebP image."""


def open_photo(source: Path | bytes, formats: tuple[str, ...] = ALLOWED_FORMATS) -> Image.Image:
    """Open an image, trying only the allowed decoders; raises NotAPhoto otherwise."""
    fp = io.BytesIO(source) if isinstance(source, bytes) else source
    try:
        image = Image.open(fp, formats=list(formats))  # reads the header only
        if image.width * image.height > MAX_PIXELS:
            raise NotAPhoto(f"image too large: {image.width} x {image.height} pixels")
        image.load()  # decode now, so a broken file fails here and not later
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise NotAPhoto(f"not a {', '.join(formats)} image: {exc}") from exc
    return image


def clean_photo(
    source: Path | bytes, formats: tuple[str, ...] = ALLOWED_FORMATS, max_edge: int = MAX_EDGE
) -> bytes:
    """Re-encode a photo as JPEG from its pixels only: no EXIF (camera, time, GPS) survives.

    Applies the EXIF rotation first so the photo stays upright, then downscales to `max_edge`.
    The same input always gives the same bytes, so hashing the result still deduplicates.
    """
    with open_photo(source, formats) as original:
        upright = ImageOps.exif_transpose(original).convert("RGB")
    upright.thumbnail((max_edge, max_edge))
    pixels_only = Image.new("RGB", upright.size)
    pixels_only.paste(upright)
    out = io.BytesIO()
    pixels_only.save(out, "JPEG", quality=88)
    return out.getvalue()
