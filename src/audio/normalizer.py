from __future__ import annotations

import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class TimeRangeMetric:
    start_ms: int
    end_ms: int
    peak_db: float
    avg_db: float


@dataclass(frozen=True)
class TrackEnergyReport:
    source_file: str
    duration_ms: int
    global_rms_db: float
    global_peak_db: float
    peaks: list[TimeRangeMetric]
    silences: list[TimeRangeMetric]


@dataclass(frozen=True)
class NormalizedTrackResult:
    source_file: str
    output_file: str
    target_lufs: float
    true_peak_db: float
    compressed: bool
    energy_before: TrackEnergyReport
    energy_after: TrackEnergyReport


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


def _read_pcm16_mono(wav_path: Path) -> tuple[np.ndarray, int]:
    """Read a 16-bit PCM WAV as float64 mono in [-1.0, 1.0]."""
    with wave.open(str(wav_path), "rb") as reader:
        channels = reader.getnchannels()
        sampwidth = reader.getsampwidth()
        sample_rate = reader.getframerate()
        n_frames = reader.getnframes()
        raw = reader.readframes(n_frames)

    if sampwidth != 2:
        raise ValueError(f"Expected 16-bit PCM WAV, got {sampwidth * 8}-bit: {wav_path}")

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    return samples, sample_rate


def _rms_to_dbfs(rms: float) -> float:
    return float(20.0 * np.log10(max(rms, 1e-9)))


def _group_window_flags(
    flags: np.ndarray,
    window_dbs: np.ndarray,
    window_ms: int,
    total_ms: int,
    min_duration_ms: int,
) -> list[TimeRangeMetric]:
    ranges: list[TimeRangeMetric] = []
    start_idx: int | None = None

    for i, active in enumerate(flags):
        if active and start_idx is None:
            start_idx = i
        elif not active and start_idx is not None:
            start_ms = start_idx * window_ms
            end_ms = min(i * window_ms, total_ms)
            if end_ms - start_ms >= min_duration_ms:
                seg = window_dbs[start_idx:i]
                ranges.append(
                    TimeRangeMetric(
                        start_ms=start_ms,
                        end_ms=end_ms,
                        peak_db=round(float(np.max(seg)), 2),
                        avg_db=round(float(np.mean(seg)), 2),
                    )
                )
            start_idx = None

    if start_idx is not None:
        start_ms = start_idx * window_ms
        end_ms = total_ms
        if end_ms - start_ms >= min_duration_ms:
            seg = window_dbs[start_idx:]
            ranges.append(
                TimeRangeMetric(
                    start_ms=start_ms,
                    end_ms=end_ms,
                    peak_db=round(float(np.max(seg)), 2),
                    avg_db=round(float(np.mean(seg)), 2),
                )
            )

    return ranges


def analyze_track_energy(
    wav_path: str | Path,
    window_ms: int = 250,
    peak_db_threshold: float = -10.0,
    silence_db_threshold: float = -45.0,
    min_peak_ms: int = 250,
    min_silence_ms: int = 800,
) -> TrackEnergyReport:
    """Measure global RMS/peak and locate high-energy bursts (rage/laughs) and silences."""
    path = Path(wav_path)
    if not path.is_file():
        raise FileNotFoundError(f"WAV file not found: {path}")

    samples, sr = _read_pcm16_mono(path)
    total_ms = int(round(len(samples) * 1000.0 / sr)) if sr > 0 else 0

    if len(samples) == 0:
        return TrackEnergyReport(
            source_file=str(path),
            duration_ms=0,
            global_rms_db=-180.0,
            global_peak_db=-180.0,
            peaks=[],
            silences=[],
        )

    global_rms_db = round(_rms_to_dbfs(float(np.sqrt(np.mean(samples**2)))), 2)
    global_peak_db = round(_rms_to_dbfs(float(np.max(np.abs(samples)))), 2)

    win_samples = max(1, int(round(sr * window_ms / 1000.0)))
    n_windows = int(np.ceil(len(samples) / win_samples))
    window_dbs = np.empty(n_windows, dtype=np.float64)

    for idx in range(n_windows):
        chunk = samples[idx * win_samples : (idx + 1) * win_samples]
        rms = float(np.sqrt(np.mean(chunk**2))) if len(chunk) > 0 else 0.0
        window_dbs[idx] = _rms_to_dbfs(rms)

    peaks = _group_window_flags(
        flags=window_dbs >= peak_db_threshold,
        window_dbs=window_dbs,
        window_ms=window_ms,
        total_ms=total_ms,
        min_duration_ms=min_peak_ms,
    )
    silences = _group_window_flags(
        flags=window_dbs <= silence_db_threshold,
        window_dbs=window_dbs,
        window_ms=window_ms,
        total_ms=total_ms,
        min_duration_ms=min_silence_ms,
    )

    return TrackEnergyReport(
        source_file=str(path),
        duration_ms=total_ms,
        global_rms_db=global_rms_db,
        global_peak_db=global_peak_db,
        peaks=peaks,
        silences=silences,
    )


def normalize_wav_file(
    source_wav: str | Path,
    output_wav: str | Path,
    target_lufs: float = -14.0,
    true_peak_db: float = -1.0,
    lra: float = 11.0,
    compress: bool = True,
) -> NormalizedTrackResult:
    """Normalize a voice WAV to target LUFS with soft compression (preserves rage without clipping)."""
    src = Path(source_wav)
    if not src.is_file():
        raise FileNotFoundError(f"Source WAV not found: {src}")

    dst = Path(output_wav)
    dst.parent.mkdir(parents=True, exist_ok=True)

    energy_before = analyze_track_energy(src)

    filters: list[str] = []
    if compress:
        filters.append("acompressor=threshold=-18dB:ratio=3:attack=5:release=80:makeup=1")
    filters.append(f"loudnorm=I={target_lufs}:TP={true_peak_db}:LRA={lra}")
    filter_chain = ",".join(filters)

    ffmpeg_exe = _resolve_ffmpeg()
    cmd = [
        ffmpeg_exe,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src),
        "-af",
        filter_chain,
        "-ar",
        "48000",
        "-c:a",
        "pcm_s16le",
        str(dst),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg normalization failed: {proc.stderr.strip()}")

    energy_after = analyze_track_energy(dst)
    return NormalizedTrackResult(
        source_file=str(src),
        output_file=str(dst),
        target_lufs=target_lufs,
        true_peak_db=true_peak_db,
        compressed=compress,
        energy_before=energy_before,
        energy_after=energy_after,
    )
