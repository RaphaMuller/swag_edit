"""Read-only audio extraction from gameplay recordings via FFmpeg."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import imageio_ffmpeg


def resolve_ffmpeg_binary() -> str:
    """Return system FFmpeg path if available, otherwise bundled imageio-ffmpeg binary."""
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _run_ffmpeg_extract(
    ffmpeg_bin: str,
    source_video: Path,
    output_wav: Path,
    track_index: int,
    sample_rate: int,
) -> subprocess.CompletedProcess[str]:
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(source_video),
        "-map",
        f"0:a:{track_index}",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-c:a",
        "pcm_s16le",
        str(output_wav),
    ]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=False,
    )


def extract_audio(
    source_video: Path,
    output_wav: Path,
    audio_track: int | None = None,
    sample_rate: int = 16000,
) -> tuple[Path, int]:
    """Extract a mono 16kHz PCM WAV from source_video without modifying the source.

    When audio_track is None, attempts track 1 (OBS mic) first and falls back to track 0.
    Returns (output_wav_path, used_track_index).
    """
    source_video = Path(source_video)
    output_wav = Path(output_wav)

    if not source_video.is_file():
        raise FileNotFoundError(f"Source video not found: {source_video}")

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = resolve_ffmpeg_binary()

    tracks_to_try = [audio_track] if audio_track is not None else [1, 0]
    last_error = ""

    for track in tracks_to_try:
        result = _run_ffmpeg_extract(
            ffmpeg_bin=ffmpeg_bin,
            source_video=source_video,
            output_wav=output_wav,
            track_index=track,
            sample_rate=sample_rate,
        )
        if result.returncode == 0 and output_wav.is_file() and output_wav.stat().st_size > 44:
            return output_wav, track
        last_error = result.stderr.strip()

    raise RuntimeError(
        f"FFmpeg failed to extract audio from '{source_video}'. Last error:\n{last_error}"
    )
