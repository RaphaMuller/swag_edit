"""Audio energy (RMS dBFS), vocal peak detection, and abrupt silence analysis."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.io import wavfile

EPSILON = 1e-10


@dataclass(frozen=True)
class AnalysisConfig:
    """Deterministic thresholds defined by the swag-audio-intel skill."""

    window_ms: int = 500
    hop_ms: int = 250
    shout_threshold_db: float = -10.0
    animated_threshold_db: float = -18.0
    silence_threshold_db: float = -35.0
    tension_min_silence_sec: float = 4.0
    abrupt_drop_db: float = 20.0
    abrupt_drop_window_ms: int = 100
    merge_gap_sec: float = 2.0
    min_event_duration_sec: float = 0.5


@dataclass
class AudioEvent:
    """Single detected vocal/audio event aligned with the telemetry.json contract."""

    id: str
    timestamp_start: float
    timestamp_end: float
    peak_rms_db: float
    classification: str
    transcription: str = ""
    abrupt_silence: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "timestamp_start": round(self.timestamp_start, 2),
            "timestamp_end": round(self.timestamp_end, 2),
            "peak_rms_db": round(self.peak_rms_db, 2),
            "classification": self.classification,
            "transcription": self.transcription,
            "abrupt_silence": self.abrupt_silence,
        }


def load_wav_mono(wav_path: Path) -> tuple[int, np.ndarray]:
    """Load WAV file into normalized mono float32 samples in [-1.0, 1.0]."""
    sample_rate, data = wavfile.read(str(wav_path))

    if data.ndim > 1:
        data = data.mean(axis=1)

    if np.issubdtype(data.dtype, np.integer):
        max_val = float(np.iinfo(data.dtype).max)
        samples = data.astype(np.float32) / max_val
    else:
        samples = data.astype(np.float32)

    return int(sample_rate), samples


def compute_rms_dbfs(
    samples: np.ndarray,
    sample_rate: int,
    window_ms: int,
    hop_ms: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute windowed RMS energy in dBFS and corresponding window start timestamps."""
    window_size = max(1, int(sample_rate * window_ms / 1000))
    hop_size = max(1, int(sample_rate * hop_ms / 1000))

    if len(samples) < window_size:
        rms = float(np.sqrt(np.mean(samples**2) + EPSILON))
        return np.array([0.0], dtype=np.float64), np.array([20.0 * np.log10(rms)], dtype=np.float64)

    num_windows = 1 + (len(samples) - window_size) // hop_size
    indices = np.arange(window_size)[None, :] + (np.arange(num_windows) * hop_size)[:, None]
    frames = samples[indices]

    rms = np.sqrt(np.mean(frames**2, axis=1) + EPSILON)
    rms_db = 20.0 * np.log10(rms)
    times_sec = (np.arange(num_windows) * hop_size) / float(sample_rate)

    return times_sec, rms_db


def _detect_abrupt_silence(
    samples: np.ndarray,
    sample_rate: int,
    event_start: float,
    event_end: float,
    config: AnalysisConfig,
) -> bool:
    """Return True if energy drops > abrupt_drop_db within abrupt_drop_window_ms near event end."""
    sub_win = max(1, int(sample_rate * config.abrupt_drop_window_ms / 1000))
    start_idx = max(0, int(event_start * sample_rate))
    end_idx = min(len(samples), int((event_end + 0.5) * sample_rate))
    segment = samples[start_idx:end_idx]

    if len(segment) < sub_win * 2:
        return False

    num_blocks = len(segment) // sub_win
    blocks = segment[: num_blocks * sub_win].reshape(num_blocks, sub_win)
    block_db = 20.0 * np.log10(np.sqrt(np.mean(blocks**2, axis=1) + EPSILON))

    for i in range(len(block_db) - 1):
        if block_db[i] > config.animated_threshold_db:
            if (block_db[i] - block_db[i + 1]) >= config.abrupt_drop_db:
                return True
    return False


def _has_preceding_tension_silence(
    times_sec: np.ndarray,
    rms_db: np.ndarray,
    event_start: float,
    config: AnalysisConfig,
) -> bool:
    """Return True if at least tension_min_silence_sec immediately before event is below silence_threshold_db."""
    if event_start < config.tension_min_silence_sec:
        return False

    window_start = event_start - config.tension_min_silence_sec
    mask = (times_sec >= window_start) & (times_sec < event_start)
    if not np.any(mask):
        return False

    return bool(np.all(rms_db[mask] < config.silence_threshold_db))


def analyze_audio(
    wav_path: Path,
    config: AnalysisConfig | None = None,
) -> tuple[float, list[AudioEvent]]:
    """Analyze a mono WAV file and return (duration_seconds, detected_events)."""
    cfg = config or AnalysisConfig()
    sample_rate, samples = load_wav_mono(Path(wav_path))
    duration_seconds = len(samples) / float(sample_rate)

    if duration_seconds == 0.0:
        return 0.0, []

    times_sec, rms_db = compute_rms_dbfs(
        samples=samples,
        sample_rate=sample_rate,
        window_ms=cfg.window_ms,
        hop_ms=cfg.hop_ms,
    )

    active_indices = np.where(rms_db > cfg.animated_threshold_db)[0]
    if len(active_indices) == 0:
        return round(duration_seconds, 2), []

    window_sec = cfg.window_ms / 1000.0
    grouped_spans: list[tuple[int, int]] = []
    span_start_idx = int(active_indices[0])
    prev_idx = span_start_idx

    for idx in active_indices[1:]:
        idx_int = int(idx)
        gap_sec = float(times_sec[idx_int] - (times_sec[prev_idx] + window_sec))
        if gap_sec <= cfg.merge_gap_sec:
            prev_idx = idx_int
        else:
            grouped_spans.append((span_start_idx, prev_idx))
            span_start_idx = idx_int
            prev_idx = idx_int
    grouped_spans.append((span_start_idx, prev_idx))

    events: list[AudioEvent] = []
    for start_idx, end_idx in grouped_spans:
        ts_start = float(times_sec[start_idx])
        ts_end = min(duration_seconds, float(times_sec[end_idx] + window_sec))

        if (ts_end - ts_start) < cfg.min_event_duration_sec:
            continue

        peak_db = float(np.max(rms_db[start_idx : end_idx + 1]))
        preceded_by_silence = _has_preceding_tension_silence(times_sec, rms_db, ts_start, cfg)
        abrupt_silence = _detect_abrupt_silence(samples, sample_rate, ts_start, ts_end, cfg)

        if preceded_by_silence and peak_db > cfg.shout_threshold_db:
            classification = "clutch_tension"
        elif peak_db > cfg.shout_threshold_db:
            classification = "shout_reaction"
        else:
            classification = "animated_speech"

        events.append(
            AudioEvent(
                id=f"evt_{len(events) + 1:03d}",
                timestamp_start=ts_start,
                timestamp_end=ts_end,
                peak_rms_db=peak_db,
                classification=classification,
                abrupt_silence=abrupt_silence,
            )
        )

    return round(duration_seconds, 2), events
