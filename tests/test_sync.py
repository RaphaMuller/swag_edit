from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from src.audio.sync import estimate_offset_ms, sync_bot_track_to_video


def _make_speech_like_signal(duration_sec: float, sr: int = 8000, seed: int = 42) -> np.ndarray:
    """Generate a broadband bursty signal (mimics speech envelope) for cross-correlation tests."""
    rng = np.random.default_rng(seed)
    n = int(round(duration_sec * sr))
    sig = np.zeros(n, dtype=np.float64)
    # Add several short voice-like bursts
    for start_s, dur_s in [(1.0, 0.6), (2.4, 0.8), (4.5, 0.5), (6.2, 0.9)]:
        i0 = int(start_s * sr)
        i1 = min(n, int((start_s + dur_s) * sr))
        if i0 < n:
            sig[i0:i1] = rng.normal(0.0, 0.35, size=i1 - i0)
    return np.clip(sig, -1.0, 1.0)


def _write_wav(path: Path, samples: np.ndarray, sr: int = 8000) -> None:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sr)
        writer.writeframes(pcm.tobytes())


def test_estimate_offset_positive_shift() -> None:
    sr = 8000
    base = _make_speech_like_signal(10.0, sr=sr, seed=1)
    shift_ms = 2350
    shift_samples = int(round(shift_ms * sr / 1000.0))

    # Target starts 2.35s AFTER reference
    reference = base
    target = base[shift_samples:]

    res = estimate_offset_ms(reference, target, sample_rate=sr)
    assert abs(res.offset_ms - shift_ms) < 5.0
    assert res.confidence > 20.0


def test_estimate_offset_negative_shift_with_noise() -> None:
    sr = 8000
    rng = np.random.default_rng(99)
    base = _make_speech_like_signal(10.0, sr=sr, seed=2)
    shift_ms = -1100
    shift_samples = int(round(abs(shift_ms) * sr / 1000.0))

    # Target starts 1.10s BEFORE reference, plus mild codec-like noise
    reference = base[shift_samples:]
    target = np.clip(base + rng.normal(0.0, 0.05, size=len(base)), -1.0, 1.0)

    res = estimate_offset_ms(reference, target, sample_rate=sr)
    assert abs(res.offset_ms - shift_ms) < 10.0
    assert res.confidence > 15.0


def test_estimate_offset_uncorrelated_signals_low_confidence() -> None:
    sr = 8000
    ref = _make_speech_like_signal(6.0, sr=sr, seed=10)
    tgt = _make_speech_like_signal(6.0, sr=sr, seed=20)

    res = estimate_offset_ms(ref, tgt, sample_rate=sr)
    assert res.confidence < 10.0


def test_sync_bot_track_to_video_via_ffmpeg(tmp_path: Path) -> None:
    sr = 16000
    base = _make_speech_like_signal(8.0, sr=sr, seed=7)
    shift_ms = 1250
    shift_samples = int(round(shift_ms * sr / 1000.0))

    obs_mic = tmp_path / "obs_mic.wav"
    bot_wav = tmp_path / "bot_rapha.wav"
    _write_wav(obs_mic, base, sr=sr)
    _write_wav(bot_wav, base[shift_samples:], sr=sr)

    res = sync_bot_track_to_video(
        video_path=obs_mic,
        bot_wav_path=bot_wav,
        video_audio_stream_index=0,
        sample_rate=8000,
    )
    assert abs(res.offset_ms - shift_ms) < 5.0
    assert res.confidence > 20.0
