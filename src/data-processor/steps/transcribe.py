"""Step 1 (audio): transcribe a voice note and compute voice features from word timestamps.

Voice carries signal that text does not: how fast someone speaks and how often and how long
they pause. We compute those features from whisper's word-level timestamps:

- speech_rate_wpm: words per minute between the first word's start and the last word's end
- pause_count / mean_pause_ms / max_pause_ms: gaps between consecutive words over 300 ms
- low_confidence: whisper's own uncertainty (low average log-probability or likely silence)

These are descriptive features for later modelling, not a clinical measure of anything.
"""

from pathlib import Path

import models
from reminisce_common.schemas import Transcript

PAUSE_THRESHOLD_MS = 300
LOW_LOGPROB = -1.0
HIGH_NO_SPEECH = 0.6


def voice_features(transcript: Transcript) -> dict:
    """Speech rate, pauses and a confidence flag from one transcript (pure function)."""
    words = transcript.words
    duration_s = (words[-1].end - words[0].start) if words else 0.0
    gaps_ms = [(nxt.start - cur.end) * 1000 for cur, nxt in zip(words, words[1:], strict=False)]
    pauses = [g for g in gaps_ms if g > PAUSE_THRESHOLD_MS]
    low_conf = (
        (transcript.avg_logprob is not None and transcript.avg_logprob < LOW_LOGPROB)
        or (
            transcript.max_no_speech_prob is not None
            and transcript.max_no_speech_prob > HIGH_NO_SPEECH
        )
        or not words
    )
    return {
        "duration_s": round(duration_s, 2),
        "speech_rate_wpm": round(len(words) / (duration_s / 60), 1) if duration_s > 0 else None,
        "pause_count": len(pauses),
        "mean_pause_ms": round(sum(pauses) / len(pauses), 1) if pauses else 0.0,
        "max_pause_ms": round(max(pauses), 1) if pauses else 0.0,
        "avg_logprob": transcript.avg_logprob,
        "low_confidence": bool(low_conf),
    }


def run(
    audio_path: Path, scope: models.Scope, allow_external: bool = False
) -> tuple[Transcript, dict]:
    """Transcribe one audio file and return (transcript, voice features)."""
    transcript = models.transcribe(audio_path, scope, allow_external)
    return transcript, voice_features(transcript)
