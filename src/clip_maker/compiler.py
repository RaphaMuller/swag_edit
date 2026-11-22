"""Lossless FFmpeg concat compiler for joining rendered clips into one highlight video."""

from __future__ import annotations

import subprocess
from pathlib import Path

from src.audio_intel.extractor import resolve_ffmpeg_binary


def compile_clips(
    clip_paths: list[Path],
    output_path: Path,
    ffmpeg_bin: str | None = None,
) -> Path:
    """Concatenate rendered clips with identical codec params into a single MP4 via concat demuxer."""
    valid_paths = [Path(p).resolve() for p in clip_paths if Path(p).is_file()]
    if not valid_paths:
        raise ValueError("No valid rendered clips provided for compilation.")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    concat_list_path = output_path.parent / f".{output_path.stem}_concat.txt"

    lines = []
    for path in valid_paths:
        # Escape single quotes for FFmpeg concat demuxer syntax
        escaped = path.as_posix().replace("'", "'\\''")
        lines.append(f"file '{escaped}'")

    concat_list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    binary = ffmpeg_bin or resolve_ffmpeg_binary()

    try:
        cmd = [
            binary,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list_path),
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg concat failed:\n{result.stderr.strip()[-500:]}")
    finally:
        if concat_list_path.exists():
            concat_list_path.unlink()

    return output_path
