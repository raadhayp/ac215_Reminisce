"""The synthetic-vs-real comparison writes aggregates only (made-up 'real' data here)."""

import yaml

from generator.compare_real import main

SECRET = "Zyxwvut"  # a made-up name that must never reach the output


def _fake_real(root, n_items: int):
    folder = root / "pilot-01"
    folder.mkdir(parents=True)
    items = [
        {
            "media_file": f"m{i}.jpg",
            "uploader_name": SECRET,
            "uploader_relationship": "daughter",
            "notes": f"We went to the lake with {SECRET} and my brother in summer number {i}.",
            "approx_date": "1985",
            "place": "a lake",
            "people_mentioned": [SECRET],
        }
        for i in range(n_items)
    ]
    manifest = {"family_id": "pilot-01", "focal_person": {"name": SECRET, "birth_year": 1950}}
    (folder / "manifest.yaml").write_text(yaml.safe_dump({**manifest, "items": items}))


def test_comparison_has_aggregates_and_no_text(ci_dataset, tmp_path):
    out, _ = ci_dataset
    _fake_real(tmp_path / "real", 12)
    page = tmp_path / "cmp.md"
    assert main(["--real", str(tmp_path / "real"), "--dataset", str(out), "--out", str(page)]) == 0
    text = page.read_text()
    assert "| real | pilot descriptions | 12 |" in text
    assert "| synthetic | ci |" in text and "ci writer | template" in text
    assert SECRET not in text and "lake" not in text


def test_small_real_groups_are_not_shown(ci_dataset, tmp_path):
    out, _ = ci_dataset
    _fake_real(tmp_path / "real", 3)
    page = tmp_path / "cmp.md"
    main(["--real", str(tmp_path / "real"), "--dataset", str(out), "--out", str(page)])
    assert "pilot descriptions" not in page.read_text()
