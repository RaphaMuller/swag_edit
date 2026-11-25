from __future__ import annotations

import hashlib
import json
import wave
from pathlib import Path

import numpy as np
import pytest

from src.audio.slicer import load_session_metadata, slice_session, slice_wav_file


def _write_synthetic_wav(
    path: Path,
    duration_sec: float = 10.0,
    sample_rate: int = 48000,
    channels: int = 1,
    freq_hz: float = 440.0,
) -> np.ndarray:
    """Create a deterministic 16-bit PCM WAV with a unique ramp + tone."""
    n_samples = int(round(duration_sec * sample_rate))
    t = np.arange(n_samples, dtype=np.float64) / sample_rate
    signal = (0.5 * np.sin(2.0 * np.pi * freq_hz * t) * 32767.0).astype(np.int16)
    if channels > 1:
        signal = np.repeat(signal[:, None], channels, axis=1)

    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(signal.tobytes())

    return signal


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_load_session_metadata_valid(tmp_path: Path) -> None:
    meta_file = tmp_path / "metadata.json"
    meta_file.write_text(
        json.dumps(
            {
                "sessionId": "rec_001",
                "startedAt": "2026-11-24T20:00:00.000Z",
                "endedAt": "2026-11-24T20:10:00.000Z",
                "totalDurationSeconds": 600,
                "markers": [
                    {"name": "Partida 1", "startMs": 1000, "endMs": 5000},
                ],
                "tracks": [
                    {"userId": "123", "displayName": "Rapha", "file": "Rapha_123.wav"},
                ],
            }
        ),
        encoding="utf-8",
    )

    session = load_session_metadata(meta_file)
    assert session.session_id == "rec_001"
    assert len(session.tracks) == 1
    assert session.tracks[0].display_name == "Rapha"
    assert len(session.markers) == 1
    assert session.markers[0].start_ms == 1000
    assert session.markers[0].end_ms == 5000


@pytest.mark.parametrize(
    "payload",
    [
        {"sessionId": "", "tracks": [{"userId": "1", "displayName": "A", "file": "a.wav"}], "markers": [{"name": "M1", "startMs": 0, "endMs": 1000}]},
        {"sessionId": "s1", "tracks": [], "markers": [{"name": "M1", "startMs": 0, "endMs": 1000}]},
        {"sessionId": "s1", "tracks": [{"userId": "1", "displayName": "A", "file": "a.wav"}], "markers": []},
        {"sessionId": "s1", "tracks": [{"userId": "1", "displayName": "A", "file": "a.wav"}], "markers": [{"name": "M1", "startMs": -10, "endMs": 1000}]},
        {"sessionId": "s1", "tracks": [{"userId": "1", "displayName": "A", "file": "a.wav"}], "markers": [{"name": "M1", "startMs": 2000, "endMs": 2000}]},
        {"sessionId": "s1", "tracks": [{"userId": "1", "displayName": "A", "file": "a.wav"}], "markers": [{"name": "M1", "startMs": 3000, "endMs": 1000}]},
    ],
)
def test_load_session_metadata_invalid(tmp_path: Path, payload: dict) -> None:
    meta_file = tmp_path / "metadata.json"
    meta_file.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError):
        load_session_metadata(meta_file)


def test_slice_wav_file_exact_samples_and_readonly_source(tmp_path: Path) -> None:
    src = tmp_path / "Rapha_123.wav"
    dst = tmp_path / "out" / "rapha_slice.wav"
    original_signal = _write_synthetic_wav(src, duration_sec=6.0, sample_rate=48000, channels=1)
    original_hash = _sha256(src)

    actual_start, actual_end, sr, ch = slice_wav_file(src, dst, start_ms=1500, end_ms=4250)

    assert actual_start == 1500
    assert actual_end == 4250
    assert sr == 48000
    assert ch == 1
    assert _sha256(src) == original_hash

    with wave.open(str(dst), "rb") as reader:
        sliced = np.frombuffer(reader.readframes(reader.getnframes()), dtype=np.int16)

    expected_start = int(1.5 * 48000)
    expected_end = int(4.25 * 48000)
    np.testing.assert_array_equal(sliced, original_signal[expected_start:expected_end])


def test_slice_wav_file_clamps_end_to_duration(tmp_path: Path) -> None:
    src = tmp_path / "short.wav"
    dst = tmp_path / "short_out.wav"
    _write_synthetic_wav(src, duration_sec=3.0, sample_rate=48000)

    actual_start, actual_end, _, _ = slice_wav_file(src, dst, start_ms=1000, end_ms=9000)
    assert actual_start == 1000
    assert actual_end == 3000


def test_slice_session_multi_track_and_filter(tmp_path: Path) -> None:
    rec_dir = tmp_path / "rec_100"
    rec_dir.mkdir()
    _write_synthetic_wav(rec_dir / "Rapha_123.wav", duration_sec=10.0, freq_hz=440.0)
    _write_synthetic_wav(rec_dir / "AmigoA_456.wav", duration_sec=10.0, freq_hz=880.0)

    meta_file = rec_dir / "metadata.json"
    meta_file.write_text(
        json.dumps(
            {
                "sessionId": "rec_100",
                "markers": [
                    {"name": "Partida 1", "startMs": 1000, "endMs": 4000},
                    {"name": "Partida 2", "startMs": 5000, "endMs": 8500},
                ],
                "tracks": [
                    {"userId": "123", "displayName": "Rapha", "file": "Rapha_123.wav"},
                    {"userId": "456", "displayName": "AmigoA", "file": "AmigoA_456.wav"},
                ],
            }
        ),
        encoding="utf-8",
    )

    out_dir = tmp_path / "sliced"
    results = slice_session(meta_file, out_dir, marker_names=["Partida 2"])

    assert len(results) == 1
    match = results[0]
    assert match.marker_name == "Partida 2"
    assert match.slug == "partida_2"
    assert len(match.tracks) == 2
    assert all(t.duration_ms == 3500 for t in match.tracks)
    assert all(Path(t.output_file).is_file() for t in match.tracks)
    assert (Path(match.output_dir) / "match_metadata.json").is_file()


def test_load_session_metadata_accepts_absolute_wav_path(tmp_path: Path) -> None:
    wav_abs = tmp_path / "montilla5k_266.wav"
    _write_synthetic_wav(wav_abs, duration_sec=4.0)
    meta_file = tmp_path / "metadata.json"
    meta_file.write_text(
        json.dumps(
            {
                "sessionId": "rec_abs",
                "durationSeconds": 4,
                "markers": [{"name": "Partida 1", "startMs": 500, "endMs": 2500}],
                "tracks": [
                    {"userId": "266", "displayName": "montilla5k", "wavPath": str(wav_abs)},
                ],
            }
        ),
        encoding="utf-8",
    )

    results = slice_session(meta_file, tmp_path / "out")
    assert len(results) == 1
    assert results[0].tracks[0].duration_ms == 2000
