"""Photo/voice match scores, to choose MEDIA_MISMATCH_MARGIN.

For every upload with a voice note it scores the true pairing (each photo with its own voice
note and notes) and simulated swaps: for every two photos of a family, the same family with
those two voice notes exchanged. The processor's rule (steps/media_check.py) flags two photos
when exchanging their voice notes raises the summed cosine by more than the margin. A good
margin flags few genuine photos and catches most swaps. For comparison it also prints the
old absolute rule (cosine below a threshold). `--swap pilot-07:3:5` prints one specific swap.

Replays recorded model responses only (MOCK_MODELS=true: no API calls, no cost); an upload
with no recorded response gets the processor's stub and is reported. Prints scores,
aggregates, family ids and upload numbers only, never notes, transcripts or scene text, so
it is safe to run on real data.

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
THRESHOLDS = (0.50, 0.56, 0.60)  # the old absolute rule; 0.56 was its default
MARGINS = (0.0, 0.01, 0.02, 0.03, 0.04, 0.05)


def vectors(families, scope: str) -> dict[str, dict[int, tuple[list, list, bool]]]:
    """family -> upload number -> (scene vector, spoken vector, replayed from the cache)."""
    import models
    from reminisce_common.storage import sha256_file
    from steps import describe, media_check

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
            spoken = media_check.spoken_text(transcript.text, upload.notes.notes)
            scene_vec, spoken_vec = media_check.pair_vectors(scene, spoken)
            out.setdefault(family.family_id, {})[n] = (scene_vec, spoken_vec, recorded)
    return out


def _cos(a: list, b: list) -> float:
    from steps.media_check import cosine

    return cosine(a, b)


def _flagged(items: dict, voice_of: dict[int, int], margin: float) -> set[int]:
    """Photos the processor's rule flags when photo n carries upload voice_of[n]'s voice note."""
    from steps.media_check import suspected_swaps

    pairs = {n: (items[n][0], items[voice_of[n]][1]) for n in items}
    others = {n: {m: p for m, p in pairs.items() if m != n} for n in pairs}
    return {n for n in pairs if suspected_swaps(pairs[n], others[n], margin)}


def relative(items_by_family: dict, margin: float) -> tuple[int, int, int, int, int]:
    """(genuine photos flagged, genuine photos, swapped photos flagged, swapped photos,
    swaps caught by at least one flag), over every two-photo swap inside each family."""
    genuine = swapped = caught = n_swapped = 0
    for items in items_by_family.values():
        own = {n: n for n in items}
        genuine += len(_flagged(items, own, margin))
        for a in items:
            for b in items:
                if a < b:
                    flags = _flagged(items, own | {a: b, b: a}, margin) & {a, b}
                    swapped += len(flags)
                    caught += bool(flags)
                    n_swapped += 2
    n_genuine = sum(len(items) for items in items_by_family.values())
    return genuine, n_genuine, swapped, n_swapped, caught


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
    """Genuine and swapped cosine distributions, and each rule's flag and catch rates."""
    from steps.media_check import swap_gain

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
            f"  absolute threshold {t:.2f}: flags {flagged_true}/{len(true)} genuine photos, "
            f"catches {caught}/{len(swapped)} swapped photos"
        )
    for m in MARGINS:
        genuine, n_genuine, flagged, n_flagged, caught = relative(vecs, m)
        print(
            f"  relative margin {m:.2f}: flags {genuine}/{n_genuine} genuine photos, "
            f"{flagged}/{n_flagged} swapped photos; catches {caught}/{n_flagged // 2} swaps"
        )
    lowest = sorted(true.items(), key=lambda kv: kv[1])[:5]
    print("  lowest true pairs: " + ", ".join(f"{f} #{n} {s:.3f}" for (f, n), s in lowest))
    for family, a, b in swaps:
        items = vecs.get(family, {})
        if a in items and b in items:
            print(
                f"  swap {family} {a}<->{b}: true {true[(family, a)]:.3f}/"
                f"{true[(family, b)]:.3f}, swapped {_cos(items[a][0], items[b][1]):.3f}/"
                f"{_cos(items[b][0], items[a][1]):.3f}, gain "
                f"{swap_gain(items[a][:2], items[b][:2]):.3f}"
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
