from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.signal import correlate, correlation_lags


@dataclass(frozen=True)
class SyncResult:
    offset_ms: float
    confidence: float
    sample_rate: int
    reference_file: str | None = None
    target_file: str | None = None


def _resolve_ffmpeg() -> str:
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe:
            return exe
    except Exception:
        pass
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError("FFmpeg executable not found via imageio-ffmpeg or PATH.")


def extract_audio_track_mono(
    media_path: str | Path,
    audio_stream_index: int = 0,
    sample_rate: int = 8000,
    max_duration_sec: float | None = 180.0,
) -> np.ndarray:
    """Extract a specific audio stream from video/WAV as float64 mono PCM."""
    path = Path(media_path)
    if not path.is_file():
        raise FileNotFoundError(f"Media file not found: {path}")

    ffmpeg_exe = _resolve_ffmpeg()
    cmd = [
        ffmpeg_exe,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(path),
        "-map",
        f"0:a:{audio_stream_index}",
    ]
    if max_duration_sec is not None:
        cmd.extend(["-t", str(max_duration_sec)])

    cmd.extend(
        [
            "-ac",
            "1",
            "-ar",
            str(sample_rate),
            "-f",
            "s16le",
            "-acodec",
            "pcm_s16le",
            "pipe:1",
        ]
    )

    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(
            f"Failed to extract audio stream 0:a:{audio_stream_index} from {path.name}: {err}"
        )

    if not proc.stdout:
        return np.array([], dtype=np.float64)

    return np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float64) / 32768.0


def _normalize_signal(sig: np.ndarray) -> np.ndarray:
    centered = sig - np.mean(sig)
    std = float(np.std(centered))
    if std < 1e-9:
        return np.zeros_like(centered)
    return centered / std


def estimate_offset_ms(
    reference_signal: np.ndarray,
    target_signal: np.ndarray,
    sample_rate: int = 8000,
) -> SyncResult:
    """Estimate time offset (ms) between reference (OBS mic) and target (Discord bot WAV).

    Convention:
    - Positive offset_ms: target starts AFTER reference (shift target by +offset_ms to align).
    - Negative offset_ms: target starts BEFORE reference (shift target by offset_ms to align).
    """
    if len(reference_signal) == 0 or len(target_signal) == 0:
        raise ValueError("Reference and target signals must be non-empty.")

    ref = _normalize_signal(reference_signal)
    tgt = _normalize_signal(target_signal)

    if np.all(ref == 0) or np.all(tgt == 0):
        return SyncResult(offset_ms=0.0, confidence=0.0, sample_rate=sample_rate)

    corr = correlate(ref, tgt, mode="full", method="fft")
    lags = correlation_lags(len(ref), len(tgt), mode="full")

    peak_idx = int(np.argmax(corr))
    peak_val = float(corr[peak_idx])
    lag_samples = int(lags[peak_idx])

    std_corr = float(np.std(corr))
    confidence = round(peak_val / std_corr, 2) if std_corr > 1e-9 else 0.0
    offset_ms = round((lag_samples / float(sample_rate)) * 1000.0, 2)

    return SyncResult(
        offset_ms=offset_ms,
        confidence=confidence,
        sample_rate=sample_rate,
    )


def sync_bot_track_to_video(
    video_path: str | Path,
    bot_wav_path: str | Path,
    video_audio_stream_index: int = 1,
    sample_rate: int = 8000,
    max_duration_sec: float | None = 180.0,
) -> SyncResult:
    """Compute exact offset between an OBS video audio track (e.g., Mic) and a Discord bot WAV."""
    ref_sig = extract_audio_track_mono(
        media_path=video_path,
        audio_stream_index=video_audio_stream_index,
        sample_rate=sample_rate,
        max_duration_sec=max_duration_sec,
    )
    tgt_sig = extract_audio_track_mono(
        media_path=bot_wav_path,
        audio_stream_index=0,
        sample_rate=sample_rate,
        max_duration_sec=max_duration_sec,
    )
    res = estimate_offset_ms(ref_sig, tgt_sig, sample_rate=sample_rate)
    return SyncResult(
        offset_ms=res.offset_ms,
        confidence=res.confidence,
        sample_rate=res.sample_rate,
        reference_file=str(video_path),
        target_file=str(bot_wav_path),
    )
