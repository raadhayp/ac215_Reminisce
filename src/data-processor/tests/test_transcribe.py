"""Voice features come from whisper word timestamps."""

import json

import pytest
from conftest import FIXTURES

import models
from steps.transcribe import voice_features


def test_pause_features_from_verbose_json():
    raw = json.loads((FIXTURES / "verbose_json.json").read_text())
    features = voice_features(models.transcript_from_raw(raw))
    # gaps > 300 ms: 0.3->1.1 (800 ms) and 1.65->2.2 (550 ms)
    assert features["pause_count"] == 2
    assert features["max_pause_ms"] == 800.0
    assert features["mean_pause_ms"] == 675.0
    assert features["duration_s"] == 3.0
    assert features["speech_rate_wpm"] == 160.0  # 8 words in 3 s
    assert features["avg_logprob"] == -0.31
    assert features["low_confidence"] is False


def test_low_confidence_flags():
    raw = json.loads((FIXTURES / "verbose_json.json").read_text())
    raw["segments"][0]["avg_logprob"] = -1.4
    assert voice_features(models.transcript_from_raw(raw))["low_confidence"] is True
    empty = models.transcript_from_raw({"text": "", "words": [], "segments": []})
    features = voice_features(empty)
    assert features["low_confidence"] is True and features["speech_rate_wpm"] is None


def test_mock_transcript_replays_script_with_pauses(settings, tmp_path):
    audio = tmp_path / "note.mp3"
    audio.write_bytes(b"not really audio")
    (tmp_path / "note.mp3.script.txt").write_text("Um, so this is... the lake. Uh, yeah.")
    transcript = models.transcribe(audio, "synthetic")
    assert transcript.text.startswith("Um, so this is")
    assert voice_features(transcript)["pause_count"] >= 2
    other = tmp_path / "other.mp3"
    other.write_bytes(b"x")
    assert "voice note" in models.transcribe(other, "real").text


def test_no_api_call_without_family_consent(settings, monkeypatch, tmp_path):
    """Even with MOCK_MODELS=false, a family without consent never reaches the API."""
    monkeypatch.setattr(settings, "mock_models", False)

    def no_client():
        raise AssertionError("external API must not be called")

    monkeypatch.setattr(models, "_client", no_client)
    audio = tmp_path / "note.mp3"
    audio.write_bytes(b"x")
    photo = tmp_path / "p.jpg"
    photo.write_bytes(b"y")
    assert models.offline(allow_external=False) is True
    assert models.offline(allow_external=True) is False
    assert "voice note" in models.transcribe(audio, "real", allow_external=False).text
    scene = models.describe_photo(photo, "real", allow_external=False)
    assert scene.setting == "a family photo" and models.is_stub_scene(scene)
    assert not models.is_stub_scene(scene.model_copy(update={"mood": "festive"}))
    with pytest.raises(AssertionError, match="must not be called"):
        models.describe_photo(photo, "real", allow_external=True)
