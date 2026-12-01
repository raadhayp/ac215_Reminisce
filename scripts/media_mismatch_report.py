"""Photo/voice match scores, to choose MEDIA_MISMATCH_THRESHOLD.

For every upload with a voice note it scores the true pair (the photo with its own voice note
and notes) and, as negatives, the same family's other photos with that voice note: what a
swap inside one family would look like. A good threshold flags few true pairs and many
swapped ones. `--swap pilot-07:3:5` also prints the scores of one specific swap.

Replays recorded model responses only (MOCK_MODELS=true: no API calls, no cost); an upload
with no recorded response gets the processor's stub and is reported. Prints scores and
aggregates only, never any text from the data, so it is safe to run on real data.

    uv run --project src/data-processor --frozen python scripts/media_mismatch_report.py \
        [--real-dir data/raw/real] [--cache-dir data/cache] [--swap FAMILY:A:B]
"""

import argparse
import logging
import os
import statistics
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src" / "data-processor"), str(ROOT / "src" / "data-collector")]
THRESHOLDS = (0.50, 0.52, 0.55, 0.56, 0.57, 0.58, 0.60)


def vectors(families, scope: str) -> dict[str, dict[int, tuple[list, list, bool]]]:
    """family -> upload number -> (scene vector, spoken vector, replayed from the cache)."""
    import models
    from reminisce_common.embeddings import embed
    from reminisce_common.storage import sha256_file
    from steps import describe

    settings = models.get_settings()
    out: dict = {}
    for family in families:
        for n, upload in enumerate(family.uploads, start=1):
            if upload.audio_path is None:
                continue
            recorded = all(
                models.cache_path(scope, step, sha256_file(path), model).exists()
                for step, path, model in (
                    ("describe", upload.photo_path, settings.vlm_model),
                    ("transcribe", upload.audio_path, settings.transcribe_model),
                )
            )
            scene = describe.scene_text(models.describe_photo(upload.photo_path, scope, False))
            transcript = models.transcribe(upload.audio_path, scope, False)
            # The same text media_check.match_score builds.
            spoken = " ".join(t for t in (transcript.text, upload.notes.notes) if t.strip())
            scene_vec, spoken_vec = embed([scene, spoken])
            out.setdefault(family.family_id, {})[n] = (scene_vec, spoken_vec, recorded)
    return out


def _cos(a: list, b: list) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _stats(values: list[float]) -> str:
    values = sorted(values)
    if not values:
        return "n=0"
    q = statistics.quantiles(values, n=10) if len(values) > 1 else values * 9
    return (
        f"n={len(values)} min={values[0]:.3f} p10={q[0]:.3f} "
        f"median={statistics.median(values):.3f} p90={q[-1]:.3f} max={values[-1]:.3f}"
    )


def report(label: str, vecs: dict, swaps: list[tuple[str, int, int]]) -> None:
    """True-pair and within-family swapped-pair distributions, and each threshold's rates."""
    true = {(f, n): _cos(s, v) for f, items in vecs.items() for n, (s, v, _) in items.items()}
    swapped = [
        _cos(items[a][0], items[b][1])
        for items in vecs.values()
        for a in items
        for b in items
        if a != b
    ]
    stubbed = sum(not r for items in vecs.values() for *_, r in items.values())
    print(f"{label}: {len(vecs)} families, stubbed uploads={stubbed}")
    print(f"  true pairs:    {_stats(list(true.values()))}")
    print(f"  swapped pairs: {_stats(swapped)}")
    for t in THRESHOLDS:
        flagged_true = sum(s < t for s in true.values())
        caught = sum(s < t for s in swapped)
        print(
            f"  threshold {t:.2f}: flags {flagged_true}/{len(true)} true pairs, "
            f"catches {caught}/{len(swapped)} swapped pairs"
        )
    # Pairwise view: for two uploads of one family, is the actual pairing the better one?
    own_wins = [
        _cos(items[a][0], items[a][1]) + _cos(items[b][0], items[b][1])
        > _cos(items[a][0], items[b][1]) + _cos(items[b][0], items[a][1])
        for items in vecs.values()
        for a in items
        for b in items
        if a < b
    ]
    print(f"  pairwise: own pairing beats the swap for {sum(own_wins)}/{len(own_wins)} pairs")
    lowest = sorted(true.items(), key=lambda kv: kv[1])[:5]
    print("  lowest true pairs: " + ", ".join(f"{f} #{n} {s:.3f}" for (f, n), s in lowest))
    for family, a, b in swaps:
        items = vecs.get(family, {})
        if a in items and b in items:
            print(
                f"  swap {family} {a}<->{b}: true {true[(family, a)]:.3f}/"
                f"{true[(family, b)]:.3f}, swapped {_cos(items[a][0], items[b][1]):.3f}/"
                f"{_cos(items[b][0], items[a][1]):.3f}"
            )


def main() -> int:
    """Score the seed families and, if present, the real families."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--real-dir", type=Path, default=ROOT / "data" / "raw" / "real")
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "data" / "cache")
    parser.add_argument("--swap", action="append", default=[], help="FAMILY:A:B (1-based)")
    args = parser.parse_args()
    swaps = [(f, int(a), int(b)) for f, a, b in (s.split(":") for s in args.swap)]
    from reminisce_common.testing import apply_test_env

    os.environ.update(MOCK_MODELS="true", CACHE_DIR=str(args.cache_dir.resolve()))
    os.environ.update(REAL_DIR=str(args.real_dir.resolve()))
    apply_test_env(Path(tempfile.mkdtemp(prefix="media-check-")))
    from loaders import load_real, load_synthetic

    seed = load_synthetic(ROOT / "data" / "synthetic")
    report("seed (synthetic)", vectors(seed, "synthetic"), swaps)
    real = load_real(args.real_dir, logging.getLogger("media-check"))
    if real:
        report("real", vectors(real, "real"), swaps)
    return 0


if __name__ == "__main__":
    sys.exit(main())
