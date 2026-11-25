from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

import numpy as np

from .sync import extract_audio_track_mono

SegmentKind = Literal["lobby", "match"]


@dataclass(frozen=True)
class SessionSegment:
    kind: SegmentKind
    name: str
    start_ms: int
    end_ms: int
    match_index: int | None = None


@dataclass(frozen=True)
class SessionTimeline:
    source_file: str | None
    total_duration_ms: int
    segments: list[SessionSegment]


def _rms_db(chunk: np.ndarray) -> float:
    if len(chunk) == 0:
        return -180.0
    rms = float(np.sqrt(np.mean(chunk**2)))
    return float(20.0 * np.log10(max(rms, 1e-9)))


def detect_session_segments_from_signal(
    game_signal: np.ndarray,
    sample_rate: int = 8000,
    active_db_threshold: float = -45.0,
    min_match_ms: int = 60_000,
    min_lobby_gap_ms: int = 30_000,
    window_ms: int = 1000,
    source_file: str | None = None,
) -> SessionTimeline:
    """Partition a full session into continuous 'lobby' and 'match' segments using LoL.exe audio.

    Nothing is discarded: every millisecond from 0 to total_duration_ms belongs to either
    a 'lobby' or a 'match' segment.
    """
    total_ms = int(round(len(game_signal) * 1000.0 / sample_rate)) if sample_rate > 0 else 0
    if total_ms == 0:
        return SessionTimeline(source_file=source_file, total_duration_ms=0, segments=[])

    win_samples = max(1, int(round(sample_rate * window_ms / 1000.0)))
    n_windows = int(np.ceil(len(game_signal) / win_samples))

    active_flags = np.zeros(n_windows, dtype=bool)
    for i in range(n_windows):
        chunk = game_signal[i * win_samples : (i + 1) * win_samples]
        active_flags[i] = _rms_db(chunk) >= active_db_threshold

    # Extract raw active spans
    raw_spans: list[tuple[int, int]] = []
    start_idx: int | None = None
    for i, is_active in enumerate(active_flags):
        if is_active and start_idx is None:
            start_idx = i
        elif not is_active and start_idx is not None:
            raw_spans.append((start_idx * window_ms, min(i * window_ms, total_ms)))
            start_idx = None
    if start_idx is not None:
        raw_spans.append((start_idx * window_ms, total_ms))

    # Merge spans separated by short silences (< min_lobby_gap_ms), e.g., loading screen
    merged_spans: list[tuple[int, int]] = []
    for span_start, span_end in raw_spans:
        if merged_spans and (span_start - merged_spans[-1][1]) < min_lobby_gap_ms:
            prev_start, _ = merged_spans[-1]
            merged_spans[-1] = (prev_start, span_end)
        else:
            merged_spans.append((span_start, span_end))

    # Keep only spans long enough to be real matches
    match_spans = [(s, e) for s, e in merged_spans if (e - s) >= min_match_ms]

    # Build continuous lobby + match timeline (zero discarded audio)
    segments: list[SessionSegment] = []
    cursor = 0
    lobby_count = 0
    for match_idx, (m_start, m_end) in enumerate(match_spans, start=1):
        if m_start > cursor:
            lobby_count += 1
            segments.append(
                SessionSegment(
                    kind="lobby",
                    name=f"Lobby {lobby_count}",
                    start_ms=cursor,
                    end_ms=m_start,
                    match_index=None,
                )
            )
        segments.append(
            SessionSegment(
                kind="match",
                name=f"Partida {match_idx}",
                start_ms=m_start,
                end_ms=m_end,
                match_index=match_idx,
            )
        )
        cursor = m_end

    if cursor < total_ms:
        lobby_count += 1
        segments.append(
            SessionSegment(
                kind="lobby",
                name=f"Lobby {lobby_count}",
                start_ms=cursor,
                end_ms=total_ms,
                match_index=None,
            )
        )

    return SessionTimeline(
        source_file=source_file,
        total_duration_ms=total_ms,
        segments=segments,
    )


def detect_session_segments_from_video(
    video_path: str | Path,
    game_audio_stream_index: int = 3,
    sample_rate: int = 8000,
    active_db_threshold: float = -45.0,
    min_match_ms: int = 60_000,
    min_lobby_gap_ms: int = 30_000,
    window_ms: int = 1000,
    output_json: str | Path | None = None,
) -> SessionTimeline:
    """Detect continuous lobby/match segments from the isolated LoL.exe audio track in OBS."""
    signal = extract_audio_track_mono(
        media_path=video_path,
        audio_stream_index=game_audio_stream_index,
        sample_rate=sample_rate,
        max_duration_sec=None,
    )
    timeline = detect_session_segments_from_signal(
        game_signal=signal,
        sample_rate=sample_rate,
        active_db_threshold=active_db_threshold,
        min_match_ms=min_match_ms,
        min_lobby_gap_ms=min_lobby_gap_ms,
        window_ms=window_ms,
        source_file=str(video_path),
    )

    if output_json is not None:
        out_path = Path(output_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(asdict(timeline), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    return timeline
