from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np

from src.audio.match_detector import (
    detect_session_segments_from_signal,
    detect_session_segments_from_video,
)


def _tone(duration_sec: float, amp: float, sr: int = 8000, freq: float = 440.0) -> np.ndarray:
    t = np.arange(int(round(duration_sec * sr)), dtype=np.float64) / sr
    return amp * np.sin(2.0 * np.pi * freq * t)


def _silence(duration_sec: float, sr: int = 8000) -> np.ndarray:
    return np.zeros(int(round(duration_sec * sr)), dtype=np.float64)


def test_detect_continuous_lobby_and_matches_preserves_everything() -> None:
    sr = 8000
    # 0-20s: lobby (silent LoL.exe)
    # 20-50s: match 1 part A
    # 50-55s: 5s silence inside match 1 (must NOT split match)
    # 55-90s: match 1 part B
    # 90-130s: lobby between matches (40s > 30s gap)
    # 130-200s: match 2
    # 200-220s: post-game lobby
    sig = np.concatenate(
        [
            _silence(20.0, sr),
            _tone(30.0, 0.25, sr),
            _silence(5.0, sr),
            _tone(35.0, 0.25, sr),
            _silence(40.0, sr),
            _tone(70.0, 0.25, sr),
            _silence(20.0, sr),
        ]
    )

    timeline = detect_session_segments_from_signal(
        sig,
        sample_rate=sr,
        min_match_ms=60_000,
        min_lobby_gap_ms=30_000,
        window_ms=1000,
    )

    assert timeline.total_duration_ms == 220_000
    assert [(s.kind, s.start_ms, s.end_ms, s.match_index) for s in timeline.segments] == [
        ("lobby", 0, 20_000, None),
        ("match", 20_000, 90_000, 1),
        ("lobby", 90_000, 130_000, None),
        ("match", 130_000, 200_000, 2),
        ("lobby", 200_000, 220_000, None),
    ]
    # Verify zero gaps (100% coverage)
    for prev, curr in zip(timeline.segments, timeline.segments[1:]):
        assert prev.end_ms == curr.start_ms


def test_short_noise_in_lobby_does_not_create_false_match() -> None:
    sr = 8000
    sig = np.concatenate([_silence(15.0, sr), _tone(5.0, 0.3, sr), _silence(20.0, sr)])

    timeline = detect_session_segments_from_signal(
        sig,
        sample_rate=sr,
        min_match_ms=30_000,
        min_lobby_gap_ms=15_000,
        window_ms=1000,
    )

    assert len(timeline.segments) == 1
    assert timeline.segments[0].kind == "lobby"
    assert timeline.segments[0].start_ms == 0
    assert timeline.segments[0].end_ms == 40_000


def test_detect_session_segments_from_video_writes_json(tmp_path: Path) -> None:
    sr = 8000
    sig = np.concatenate([_silence(10.0, sr), _tone(20.0, 0.25, sr), _silence(10.0, sr)])
    wav_file = tmp_path / "lol_exe_track.wav"
    pcm = (np.clip(sig, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(wav_file), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sr)
        writer.writeframes(pcm.tobytes())

    out_json = tmp_path / "segments.json"
    timeline = detect_session_segments_from_video(
        video_path=wav_file,
        game_audio_stream_index=0,
        sample_rate=sr,
        min_match_ms=15_000,
        min_lobby_gap_ms=5_000,
        output_json=out_json,
    )

    assert len(timeline.segments) == 3
    assert out_json.is_file()
    saved = json.loads(out_json.read_text(encoding="utf-8"))
    assert [s["kind"] for s in saved["segments"]] == ["lobby", "match", "lobby"]
