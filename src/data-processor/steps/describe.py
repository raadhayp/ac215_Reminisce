"""Scene-only photo description from a vision model.

The schema (SceneDescription) has no field for names, relationships or dates, and the
prompt forbids them too: a model must never decide who is in a family photo. Everything
here is stored as unverified and labelled "Scene (unverified)" in the retrieval chunk.
"""

from pathlib import Path

import models
from reminisce_common import chunks
from reminisce_common.schemas import SceneDescription


def run(image_path: Path, scope: models.Scope, allow_external: bool = False) -> SceneDescription:
    """Describe one photo."""
    return models.describe_photo(image_path, scope, allow_external)


scene_text = chunks.scene_text  # shared with the api-service
