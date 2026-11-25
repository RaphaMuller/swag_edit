from __future__ import annotations

import json
import re
import wave
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class TrackMetadata:
    user_id: str
    display_name: str
    file: str


@dataclass(frozen=True)
class MatchMarker:
    name: str
    start_ms: int
    end_ms: int


@dataclass(frozen=True)
class SessionMetadata:
    session_id: str
    tracks: list[TrackMetadata]
    markers: list[MatchMarker]
    started_at: str | None = None
    ended_at: str | None = None
    total_duration_seconds: float | None = None


@dataclass(frozen=True)
class SlicedTrack:
    user_id: str
    display_name: str
    source_file: str
    output_file: str
    start_ms: int
    end_ms: int
    duration_ms: int
    sample_rate: int
    channels: int


@dataclass(frozen=True)
class SlicedMatch:
    session_id: str
    marker_name: str
    slug: str
    start_ms: int
    end_ms: int
    output_dir: str
    tracks: list[SlicedTrack]


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", name.strip()).strip("_").lower()
    return slug or "match"


def load_session_metadata(metadata_path: str | Path) -> SessionMetadata:
    """Load and validate Discord recorder metadata.json."""
    path = Path(metadata_path)
    if not path.is_file():
        raise FileNotFoundError(f"Metadata file not found: {path}")

    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Metadata root must be a JSON object.")

    session_id = str(raw.get("sessionId", "")).strip()
    if not session_id:
        raise ValueError("Missing or empty 'sessionId'.")

    raw_tracks = raw.get("tracks")
    if not isinstance(raw_tracks, list) or not raw_tracks:
        raise ValueError("Metadata must contain a non-empty 'tracks' list.")

    tracks: list[TrackMetadata] = []
    for idx, item in enumerate(raw_tracks):
        if not isinstance(item, dict):
            raise ValueError(f"Track at index {idx} must be an object.")
        user_id = str(item.get("userId", "")).strip()
        display_name = str(item.get("displayName", "")).strip()
        file_name = str(item.get("wavPath") or item.get("file") or "").strip()
        if not user_id or not display_name or not file_name:
            raise ValueError(
                f"Track at index {idx} requires non-empty 'userId', 'displayName', and 'file' or 'wavPath'."
            )
        tracks.append(TrackMetadata(user_id=user_id, display_name=display_name, file=file_name))

    raw_markers = raw.get("markers")
    if not isinstance(raw_markers, list) or not raw_markers:
        raise ValueError("Metadata must contain a non-empty 'markers' list.")

    markers: list[MatchMarker] = []
    for idx, item in enumerate(raw_markers):
        if not isinstance(item, dict):
            raise ValueError(f"Marker at index {idx} must be an object.")
        name = str(item.get("name", "")).strip()
        start_ms = item.get("startMs")
        end_ms = item.get("endMs")
        if not name:
            raise ValueError(f"Marker at index {idx} requires non-empty 'name'.")
        if not isinstance(start_ms, int) or not isinstance(end_ms, int):
            raise ValueError(f"Marker '{name}' requires integer 'startMs' and 'endMs'.")
        if start_ms < 0:
            raise ValueError(f"Marker '{name}' has negative startMs: {start_ms}.")
        if end_ms <= start_ms:
            raise ValueError(
                f"Marker '{name}' must have endMs > startMs (got {start_ms}..{end_ms})."
            )
        markers.append(MatchMarker(name=name, start_ms=start_ms, end_ms=end_ms))

    return SessionMetadata(
        session_id=session_id,
        tracks=tracks,
        markers=markers,
        started_at=raw.get("startedAt"),
        ended_at=raw.get("endedAt"),
        total_duration_seconds=raw.get("totalDurationSeconds") or raw.get("durationSeconds"),
    )


def slice_wav_file(
    source_wav: str | Path,
    output_wav: str | Path,
    start_ms: int,
    end_ms: int,
) -> tuple[int, int, int, int]:
    """Slice a PCM WAV file in [start_ms, end_ms] without modifying the source.

    Returns (actual_start_ms, actual_end_ms, sample_rate, channels).
    """
    if start_ms < 0 or end_ms <= start_ms:
        raise ValueError(f"Invalid slice range: start_ms={start_ms}, end_ms={end_ms}")

    src = Path(source_wav)
    if not src.is_file():
        raise FileNotFoundError(f"Source WAV not found: {src}")

    dst = Path(output_wav)
    dst.parent.mkdir(parents=True, exist_ok=True)

    with wave.open(str(src), "rb") as reader:
        params = reader.getparams()
        sample_rate = params.framerate
        channels = params.nchannels
        total_frames = params.nframes

        start_frame = min(int(round(start_ms * sample_rate / 1000.0)), total_frames)
        end_frame = min(int(round(end_ms * sample_rate / 1000.0)), total_frames)

        if end_frame <= start_frame:
            raise ValueError(
                f"Slice [{start_ms}ms, {end_ms}ms] falls outside WAV duration "
                f"({int(total_frames * 1000 / sample_rate)}ms) for {src.name}."
            )

        reader.setpos(start_frame)
        frames_bytes = reader.readframes(end_frame - start_frame)

    with wave.open(str(dst), "wb") as writer:
        writer.setparams(params)
        writer.writeframes(frames_bytes)

    actual_start_ms = int(round(start_frame * 1000.0 / sample_rate))
    actual_end_ms = int(round(end_frame * 1000.0 / sample_rate))
    return actual_start_ms, actual_end_ms, sample_rate, channels


def slice_session(
    metadata_path: str | Path,
    output_dir: str | Path,
    marker_names: Iterable[str] | None = None,
) -> list[SlicedMatch]:
    """Slice all tracks of a Discord session into per-match folders."""
    meta_path = Path(metadata_path)
    session = load_session_metadata(meta_path)
    source_dir = meta_path.parent
    out_root = Path(output_dir)

    allowed = {name.strip() for name in marker_names} if marker_names is not None else None
    selected_markers = [
        m for m in session.markers if allowed is None or m.name in allowed
    ]
    if not selected_markers:
        raise ValueError("No markers matched the requested filter.")

    results: list[SlicedMatch] = []
    for marker in selected_markers:
        slug = _slugify(marker.name)
        match_dir = out_root / slug
        match_dir.mkdir(parents=True, exist_ok=True)

        sliced_tracks: list[SlicedTrack] = []
        for track in session.tracks:
            track_path = Path(track.file)
            src_wav = track_path if track_path.is_absolute() else (source_dir / track_path)
            out_wav = match_dir / f"{_slugify(track.display_name)}_{track.user_id}.wav"
            actual_start_ms, actual_end_ms, sr, ch = slice_wav_file(
                source_wav=src_wav,
                output_wav=out_wav,
                start_ms=marker.start_ms,
                end_ms=marker.end_ms,
            )
            sliced_tracks.append(
                SlicedTrack(
                    user_id=track.user_id,
                    display_name=track.display_name,
                    source_file=str(src_wav),
                    output_file=str(out_wav),
                    start_ms=actual_start_ms,
                    end_ms=actual_end_ms,
                    duration_ms=actual_end_ms - actual_start_ms,
                    sample_rate=sr,
                    channels=ch,
                )
            )

        match_result = SlicedMatch(
            session_id=session.session_id,
            marker_name=marker.name,
            slug=slug,
            start_ms=marker.start_ms,
            end_ms=marker.end_ms,
            output_dir=str(match_dir),
            tracks=sliced_tracks,
        )
        manifest_file = match_dir / "match_metadata.json"
        manifest_file.write_text(
            json.dumps(asdict(match_result), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        results.append(match_result)

    return results
