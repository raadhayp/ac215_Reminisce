"""The intake CLI: consent, privacy (EXIF/GPS), HEIC, duplicates, and a name-free status."""

import io

import pytest
import yaml
from PIL import Image

import intake
from reminisce_common.images import MAX_EDGE


@pytest.fixture
def answers(monkeypatch):
    """Queue answers for the interactive questions."""
    queue = []
    monkeypatch.setattr("builtins.input", lambda prompt="": queue.pop(0))
    return queue


@pytest.fixture
def real_dir(tmp_path, answers):
    """A real-data folder with one family (external models declined)."""
    answers.append("no")
    code = intake.main(
        [
            "--real-dir",
            str(tmp_path),
            "new-family",
            "--family-id",
            "team-sam",
            "--focal-name",
            "Sam Rivera",
            "--focal-birth-year",
            "2003",
        ]
    )
    assert code == 0
    return tmp_path


def gps_photo(path, size=(2400, 1200)):
    """A JPEG with camera and GPS EXIF tags, like a phone photo."""
    image = Image.new("RGB", size, (200, 120, 40))
    exif = image.getexif()
    exif[0x010F] = "PhoneMaker"  # Make
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2] = "N", (42.0, 22.0, 30.0)  # GPSLatitudeRef, GPSLatitude
    gps[3], gps[4] = "W", (71.0, 6.0, 0.0)
    image.save(path, "JPEG", exif=exif)
    return path


def add(real_dir, photo, *extra):
    return intake.main(
        [
            "--real-dir",
            str(real_dir),
            "add-item",
            "--family-id",
            "team-sam",
            "--photo",
            str(photo),
            "--uploader",
            "Lee Park",
            "--relationship",
            "friend",
            "--notes",
            "Sam's first concert, in Boston with Lee.",
            *extra,
        ]
    )


def manifest(real_dir):
    return yaml.safe_load((real_dir / "team-sam" / "manifest.yaml").read_text())


def test_new_family_records_the_external_model_answer(real_dir, answers, tmp_path):
    assert manifest(real_dir)["allow_external_models"] is False
    answers.append("yes")
    intake.main(
        [
            "--real-dir",
            str(tmp_path),
            "new-family",
            "--family-id",
            "team-ok",
            "--focal-name",
            "A B",
            "--focal-birth-year",
            "2001",
        ]
    )
    assert (
        yaml.safe_load((tmp_path / "team-ok" / "manifest.yaml").read_text())[
            "allow_external_models"
        ]
        is True
    )


def test_reserved_and_duplicate_family_ids_are_refused(real_dir, answers):
    args = ["--focal-name", "X Y", "--focal-birth-year", "1990"]
    assert (
        intake.main(["--real-dir", str(real_dir), "new-family", "--family-id", "gen-x", *args]) == 2
    )
    assert (
        intake.main(["--real-dir", str(real_dir), "new-family", "--family-id", "team-sam", *args])
        == 2
    )


def test_item_without_consent_is_not_saved(real_dir, answers, tmp_path):
    answers.append("sure")  # only an explicit "yes" counts
    assert add(real_dir, gps_photo(tmp_path / "p.jpg")) == 1
    assert manifest(real_dir)["items"] == []
    assert not (real_dir / "team-sam" / "media").exists()


def test_exif_and_gps_are_stripped_and_photo_downscaled(real_dir, answers, tmp_path):
    source = gps_photo(tmp_path / "p.jpg")
    assert Image.open(source).getexif().get_ifd(0x8825)  # the input really has GPS
    answers.append("yes")
    assert add(real_dir, source, "--date", "2021-06", "--people", "Sam, Lee") == 0
    [item] = manifest(real_dir)["items"]
    stored = real_dir / "team-sam" / item["media_file"]
    data = stored.read_bytes()
    assert b"Exif" not in data and b"PhoneMaker" not in data
    with Image.open(io.BytesIO(data)) as image:
        assert not image.getexif() and max(image.size) == MAX_EDGE
    assert item["consent"] is True and item["people_mentioned"] == ["Sam", "Lee"]
    assert stored.name.startswith(item["sha256"][:16])  # content-hash name, not "p.jpg"


def test_duplicate_photo_is_refused(real_dir, answers, tmp_path):
    photo = gps_photo(tmp_path / "p.jpg")
    answers.append("yes")
    assert add(real_dir, photo) == 0
    assert add(real_dir, photo) == 2  # refused before the consent question
    assert len(manifest(real_dir)["items"]) == 1


def test_heic_is_converted_to_jpeg(real_dir, answers, tmp_path):
    source = tmp_path / "p.heic"
    try:
        Image.new("RGB", (64, 64), "blue").save(source, format="HEIF")
    except (OSError, KeyError, ValueError) as exc:
        pytest.skip(f"this pillow-heif build cannot write HEIC fixtures: {exc}")
    answers.append("yes")
    assert add(real_dir, source) == 0
    [item] = manifest(real_dir)["items"]
    assert item["media_file"].endswith(".jpg")
    assert Image.open(real_dir / "team-sam" / item["media_file"]).format == "JPEG"


def test_bad_audio_and_dates_are_refused(real_dir, answers, tmp_path):
    photo = gps_photo(tmp_path / "p.jpg")
    flac = tmp_path / "v.flac"
    flac.write_bytes(b"fLaC")
    assert add(real_dir, photo, "--voice", str(flac)) == 2
    assert add(real_dir, photo, "--date", "June 2021") == 2
    big = tmp_path / "v.m4a"
    big.write_bytes(b"\0" * (intake.MAX_AUDIO_BYTES + 1))
    assert add(real_dir, photo, "--voice", str(big)) == 2
    assert manifest(real_dir)["items"] == []


def test_voice_note_is_stored_under_a_hash_name(real_dir, answers, tmp_path):
    voice = tmp_path / "Sam at the concert.m4a"
    voice.write_bytes(b"fake m4a bytes")
    answers.append("yes")
    assert add(real_dir, gps_photo(tmp_path / "p.jpg"), "--voice", str(voice)) == 0
    [item] = manifest(real_dir)["items"]
    assert item["voice_note_file"].startswith("media/") and "Sam" not in item["voice_note_file"]


def test_status_prints_counts_but_no_names(real_dir, answers, tmp_path, capsys):
    answers.append("yes")
    add(real_dir, gps_photo(tmp_path / "p.jpg"))
    capsys.readouterr()
    assert intake.main(["--real-dir", str(real_dir), "status"]) == 0
    out = capsys.readouterr().out
    assert "P01" in out and "1/10 participants" in out
    for name in ("Sam", "Rivera", "Lee", "team-sam"):
        assert name not in out


def test_status_works_on_an_empty_folder(tmp_path, capsys):
    assert intake.main(["--real-dir", str(tmp_path / "none"), "status"]) == 0
    assert "0 families" in capsys.readouterr().out


def test_validate_and_publish(real_dir, answers, tmp_path, monkeypatch):
    answers.append("yes")
    add(real_dir, gps_photo(tmp_path / "p.jpg"), "--date", "2021")
    assert intake.main(["--real-dir", str(real_dir), "validate"]) == 0
    calls = []
    monkeypatch.setenv("DVC_CMD", "fake-dvc")
    monkeypatch.setattr(
        intake.subprocess,
        "run",
        lambda cmd, check: calls.append(cmd) or type("R", (), {"returncode": 0}),
    )
    assert intake.main(["--real-dir", str(real_dir), "publish"]) == 0
    assert calls == [["fake-dvc", "add", str(real_dir)], ["fake-dvc", "push"]]


def test_publish_refuses_invalid_data(real_dir, answers, tmp_path, monkeypatch):
    answers.append("yes")
    add(real_dir, gps_photo(tmp_path / "p.jpg"), "--date", "1990", "--people", "Sam")  # pre-birth
    monkeypatch.setattr(intake.subprocess, "run", lambda *a, **k: pytest.fail("must not run dvc"))
    assert intake.main(["--real-dir", str(real_dir), "publish"]) == 1
