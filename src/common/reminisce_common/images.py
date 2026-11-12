"""Opening family photos safely.

Photos come from families, so they are untrusted input. Pillow can decode dozens of formats,
and most of its security advisories are in decoders we never need (TIFF, BMP, GIF, PDF, ...).
Every place that opens a photo (the API upload, the processor's pHash, the intake CLI) goes
through `open_photo`, which only lets Pillow try JPEG, PNG and WebP.
"""

import io
from pathlib import Path

from PIL import Image

ALLOWED_FORMATS = ("JPEG", "PNG", "WEBP")


class NotAPhoto(ValueError):
    """The bytes are not a readable JPEG, PNG or WebP image."""


def open_photo(source: Path | bytes, formats: tuple[str, ...] = ALLOWED_FORMATS) -> Image.Image:
    """Open an image, trying only the allowed decoders; raises NotAPhoto otherwise."""
    fp = io.BytesIO(source) if isinstance(source, bytes) else source
    try:
        image = Image.open(fp, formats=list(formats))
        image.load()  # decode now, so a broken file fails here and not later
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise NotAPhoto(f"not a {', '.join(formats)} image: {exc}") from exc
    return image
