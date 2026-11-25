from __future__ import annotations

import hashlib
import wave
from pathlib import Path

import numpy as np

from src.audio.normalizer import analyze_track_energy, normalize_wav_file


def _write_wav_from_float(path: Path, samples: np.ndarray, sample_rate: int = 48000) -> None:
    clipped = np.clip(samples, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(pcm.tobytes())


def _tone(duration_sec: float, amp: float, sample_rate: int = 48000, freq: float = 440.0) -> np.ndarray:
    t = np.arange(int(round(duration_sec * sample_rate)), dtype=np.float64) / sample_rate
    return amp * np.sin(2.0 * np.pi * freq * t)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_analyze_track_energy_detects_rage_peak_and_silence(tmp_path: Path) -> None:
    sr = 48000
    # 0-2s: normal voice (~-23 dBFS), 2-3s: rage (~-3 dBFS), 3-5s: silence, 5-6s: normal voice
    signal = np.concatenate(
        [
            _tone(2.0, amp=0.10, sample_rate=sr),
            _tone(1.0, amp=0.85, sample_rate=sr),
            np.zeros(int(2.0 * sr), dtype=np.float64),
            _tone(1.0, amp=0.10, sample_rate=sr),
        ]
    )
    wav_file = tmp_path / "voice.wav"
    _write_wav_from_float(wav_file, signal, sample_rate=sr)

    report = analyze_track_energy(
        wav_file,
        window_ms=250,
        peak_db_threshold=-10.0,
        silence_db_threshold=-45.0,
        min_peak_ms=250,
        min_silence_ms=800,
    )

    assert report.duration_ms == 6000
    assert len(report.peaks) == 1
    assert report.peaks[0].start_ms == 2000
    assert report.peaks[0].end_ms == 3000

    assert len(report.silences) == 1
    assert report.silences[0].start_ms == 3000
    assert report.silences[0].end_ms == 5000


def test_normalize_wav_file_raises_quiet_voice(tmp_path: Path) -> None:
    sr = 48000
    signal = _tone(4.0, amp=0.035, sample_rate=sr)
    src = tmp_path / "quiet_voice.wav"
    dst = tmp_path / "quiet_norm.wav"
    _write_wav_from_float(src, signal, sample_rate=sr)
    src_hash = _sha256(src)

    result = normalize_wav_file(
        source_wav=src,
        output_wav=dst,
        target_lufs=-14.0,
        true_peak_db=-1.0,
        compress=True,
    )

    assert dst.is_file()
    assert _sha256(src) == src_hash
    assert result.energy_after.global_rms_db > result.energy_before.global_rms_db + 10.0
    assert result.energy_after.global_peak_db <= -0.9


def test_normalize_wav_file_compresses_rage_without_clipping(tmp_path: Path) -> None:
    sr = 48000
    # Quiet voice with a sudden rage spike (-1 dBFS)
    signal = np.concatenate(
        [
            _tone(2.0, amp=0.035, sample_rate=sr),
            _tone(1.0, amp=0.90, sample_rate=sr),
            _tone(2.0, amp=0.035, sample_rate=sr),
        ]
    )
    src = tmp_path / "raw_voice.wav"
    dst = tmp_path / "norm_voice.wav"
    _write_wav_from_float(src, signal, sample_rate=sr)
    src_hash = _sha256(src)

    result = normalize_wav_file(
        source_wav=src,
        output_wav=dst,
        target_lufs=-14.0,
        true_peak_db=-1.0,
        compress=True,
    )

    assert dst.is_file()
    assert _sha256(src) == src_hash
    # True peak must be controlled without clipping
    assert result.energy_after.global_peak_db <= -0.9
    # Rage peak must still be detected in energy_before (raw telemetry preserved)
    assert len(result.energy_before.peaks) == 1
