"""Step 2 (photo): scene-only description from a vision model.

The schema (SceneDescription) has no field for names, relationships or dates, and the
prompt forbids them too: a model must never decide who is in a family photo. Everything
here is stored as unverified and labelled "Scene (unverified)" in the retrieval chunk.
"""

from pathlib import Path

import models
from reminisce_common.schemas import SceneDescription


def run(image_path: Path, scope: models.Scope, allow_external: bool = False) -> SceneDescription:
    """Describe one photo."""
    return models.describe_photo(image_path, scope, allow_external)


def scene_text(scene: SceneDescription) -> str:
    """One line used in the chunk text (deterministic field order)."""
    parts = [
        f"setting: {scene.setting}",
        f"activities: {', '.join(scene.activities)}" if scene.activities else "",
        f"objects: {', '.join(scene.objects)}" if scene.objects else "",
        f"people visible: {scene.num_people}",
        f"era: {scene.approx_era}",
        f"mood: {scene.mood}",
    ]
    return "; ".join(p for p in parts if p)
