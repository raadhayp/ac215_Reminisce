"""Perceptual hashes: is this the same picture as one we already have?

A sha256 only matches byte-identical files. A perceptual hash (pHash, via imagehash) looks at
the image's low-frequency structure, so the same photo re-saved as JPEG, resized or scanned
again gives a hash only a few of its 64 bits away. PHASH_MAX_DISTANCE sets how many differing
bits still count as the same picture.
"""

from pathlib import Path

import imagehash

from reminisce_common.images import open_photo


def phash(path: Path) -> str:
    """64-bit pHash of a JPEG, PNG or WebP photo as 16 hex characters."""
    with open_photo(path) as image:
        return str(imagehash.phash(image))


def distance(a: str, b: str) -> int:
    """Number of differing bits between two hex hashes (0 = same picture)."""
    return int(imagehash.hex_to_hash(a) - imagehash.hex_to_hash(b))  # numpy int -> int
